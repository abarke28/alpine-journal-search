"""Build and query the alpine journal keyword index."""
import argparse
from calendar import month_name
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

if __package__:
    from .journal_sources import DATA, DEFAULT_JOURNAL, corpus_dir, issue_metadata, journals, sources
else:
    from journal_sources import DATA, DEFAULT_JOURNAL, corpus_dir, issue_metadata, journals, sources
DATABASE = DATA / "journals.sqlite3"

SCHEMA = """
CREATE TABLE journals (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE issues (
    journal_id TEXT NOT NULL REFERENCES journals(id),
    id TEXT NOT NULL,
    label TEXT NOT NULL,
    year_start INTEGER,
    year_end INTEGER,
    source_url TEXT NOT NULL,
    PRIMARY KEY (journal_id, id)
);

CREATE TABLE pages (
    id INTEGER PRIMARY KEY,
    journal_id TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    pdf_page INTEGER NOT NULL CHECK (pdf_page > 0),
    page_side TEXT NOT NULL CHECK (page_side IN ('', 'left', 'right')),
    pdf_label TEXT,
    journal_page TEXT,
    journal_page_source TEXT,
    text_source TEXT NOT NULL,
    text TEXT NOT NULL,
    FOREIGN KEY (journal_id, issue_id) REFERENCES issues(journal_id, id),
    UNIQUE (journal_id, issue_id, pdf_page, page_side)
);

CREATE VIRTUAL TABLE page_search USING fts5(
    text, content='pages', content_rowid='id', tokenize='unicode61'
);
"""

SEARCH = """
SELECT journals.id AS journal_id, journals.name AS journal, pages.issue_id AS issue,
       issues.label AS issue_label, pages.journal_page,
       pages.journal_page_source, pages.pdf_page, NULLIF(pages.page_side, '') AS page_side,
       issues.source_url || '#page=' || pages.pdf_page AS url,
       snippet(page_search, 0, '[', ']', ' … ', 28) AS snippet
FROM page_search
JOIN pages ON pages.id = page_search.rowid
JOIN issues ON issues.id = pages.issue_id AND issues.journal_id = pages.journal_id
JOIN journals ON journals.id = issues.journal_id
WHERE page_search MATCH :query
  {journal_filter}
  AND (:issue IS NULL OR pages.issue_id = :issue)
ORDER BY {sort_order}
LIMIT :limit
"""

SORT_ORDERS = {
    "relevance": "rank, pages.id",
    "oldest": "issue_date(issues.year_end, issues.id) ASC NULLS LAST, issues.journal_id, issues.id, rank, pages.id",
    "newest": "issue_date(issues.year_end, issues.id) DESC NULLS LAST, issues.journal_id, issues.id, rank, pages.id",
}
MONTHS = {alias: number for number in range(1, 13)
          for alias in (month_name[number].lower(), month_name[number][:3].lower())}
MONTHS["sept"] = 9


@lru_cache(maxsize=1024)
def issue_date(year, issue):
    if year is None:
        return None
    # Dated newsletters encode their month and sometimes their day in the ID.
    parts = issue.split("-")
    month, day = 0, 0
    for index, part in enumerate(parts):
        if part in MONTHS:
            month, day = MONTHS[part], 0
            following = parts[index + 1:index + 2]
            if following and following[0].isdigit() and 1 <= int(following[0]) <= 31:
                day = int(following[0])
    return year * 10000 + month * 100 + day


def page_rows(path, journal, issue):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            if page["issue"] != issue or page.get("journal_id", DEFAULT_JOURNAL) != journal:
                raise ValueError(f"{path} contains a page outside {journal}/{issue}")
            yield (
                journal, issue, page["pdf_page"], page.get("page_side") or "",
                page.get("pdf_label"), page.get("journal_page"),
                page.get("journal_page_source"), page["text_source"], page["text"],
            )


def build_index(database=DATABASE, *, data=DATA):
    catalog = journals(data)

    with NamedTemporaryFile(dir=database.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            with connection:
                connection.executemany("INSERT INTO journals VALUES (?, ?)", catalog.items())
                for journal in catalog:
                    for entry in sources(journal, data):
                        issue, label, start, end = issue_metadata(entry, journal)
                        connection.execute(
                            "INSERT INTO issues VALUES (?, ?, ?, ?, ?, ?)",
                            (journal, issue, label, start, end, entry["source_url"]),
                        )
                        inserted = connection.executemany(
                            """INSERT INTO pages (
                                journal_id, issue_id, pdf_page, page_side, pdf_label, journal_page,
                                journal_page_source, text_source, text
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            page_rows(corpus_dir("ocr", journal, data) / f"{issue}.jsonl", journal, issue),
                        )
                        if not inserted.rowcount:
                            raise ValueError(f"No OCR records for {journal}/{issue}")
                issue_count = connection.execute("SELECT count(*) FROM issues").fetchone()[0]
                if not issue_count:
                    raise ValueError("No issues in the source manifests")
                connection.execute("INSERT INTO page_search(page_search) VALUES ('rebuild')")
                connection.execute("INSERT INTO page_search(page_search, rank) VALUES ('integrity-check', 1)")
            page_count = connection.execute("SELECT count(*) FROM pages").fetchone()[0]
        temporary.replace(database)
    finally:
        temporary.unlink(missing_ok=True)
    return issue_count, page_count


def read_index(database):
    if not database.is_file():
        raise ValueError("Search index missing. Run the build command first.")
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return closing(connection)


def journal_options(database=DATABASE):
    with read_index(database) as connection:
        return [dict(row) for row in connection.execute("""
            SELECT journals.id, journals.name, count(issues.id) AS issue_count
            FROM journals LEFT JOIN issues ON issues.journal_id = journals.id
            GROUP BY journals.id ORDER BY journals.name
        """)]


def search(query, *, journal=None, issue=None, limit=20, sort="relevance", database=DATABASE):
    # Quote each term or phrase so punctuation cannot become an FTS operator.
    terms = [part.strip('"') for part in re.findall(r'"[^"]*"|[^\s"]+', query)]
    terms = [part for part in terms if any(character.isalnum() for character in part)]
    if not terms:
        raise ValueError("Enter at least one keyword")
    if limit < 1:
        raise ValueError("Limit must be positive")
    if sort not in SORT_ORDERS:
        raise ValueError("Choose relevance, oldest, or newest.")
    parameters = {"query": " AND ".join(f'"{term}"' for term in terms), "issue": issue, "limit": limit}
    scope = (journal,) if isinstance(journal, str) else journal
    journal_filter = ""
    if scope:
        journal_parameters = {f"journal_{index}": value for index, value in enumerate(scope)}
        placeholders = ", ".join(f":{name}" for name in journal_parameters)
        journal_filter = f"AND pages.journal_id IN ({placeholders})"
        parameters.update(journal_parameters)
    with read_index(database) as connection:
        if sort != "relevance":
            connection.create_function("issue_date", 2, issue_date, deterministic=True)
        statement = SEARCH.format(journal_filter=journal_filter, sort_order=SORT_ORDERS[sort])
        return [dict(row) for row in connection.execute(statement, parameters)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="Rebuild the SQLite file from the OCR records")
    query = commands.add_parser("search", help="Rank matching journal pages")
    query.add_argument("query", help='Keywords or quoted phrases, such as \'"Mount Logan"\'')
    query.add_argument("--journal", help="Restrict results to a journal ID, such as caj or bcmc")
    query.add_argument("--issue", help="Restrict results to an issue ID")
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--sort", choices=SORT_ORDERS, default="relevance")
    query.add_argument("--json", action="store_true", help="Print results as JSON")
    args = parser.parse_args()
    try:
        if args.command == "build":
            issues, pages = build_index()
            print(f"Indexed {pages:,} pages across {issues} issues in {DATABASE.relative_to(DATA.parent)}")
            return
        results = search(args.query, journal=args.journal, issue=args.issue, limit=args.limit, sort=args.sort)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif not results:
        print("No matching pages.")
    else:
        for hit in results:
            location = f"PDF page {hit['pdf_page']}"
            if hit["page_side"]:
                location += f", {hit['page_side']} side"
            if hit["journal_page"]:
                inferred = " (inferred)" if hit["journal_page_source"] == "inferred" else ""
                location = f"page {hit['journal_page']}{inferred} · {location}"
            print(f"{hit['journal']} {hit['issue_label']} · {location}")
            print(" ".join(hit["snippet"].split()))
            print(hit["url"])
            print()


if __name__ == "__main__":
    main()
