"""Build and query the Canadian Alpine Journal keyword index."""
import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

DATA = Path(__file__).resolve().parents[1] / "data"
DATABASE = DATA / "journals.sqlite3"

SCHEMA = """
CREATE TABLE issues (
    id TEXT PRIMARY KEY,
    journal TEXT NOT NULL,
    year_start INTEGER NOT NULL,
    year_end INTEGER NOT NULL,
    source_url TEXT NOT NULL
);

CREATE TABLE pages (
    id INTEGER PRIMARY KEY,
    issue_id TEXT NOT NULL REFERENCES issues(id),
    pdf_page INTEGER NOT NULL CHECK (pdf_page > 0),
    page_side TEXT NOT NULL CHECK (page_side IN ('', 'left', 'right')),
    pdf_label TEXT,
    journal_page TEXT,
    journal_page_source TEXT,
    text_source TEXT NOT NULL,
    text TEXT NOT NULL,
    UNIQUE (issue_id, pdf_page, page_side)
);

CREATE VIRTUAL TABLE page_search USING fts5(
    text, content='pages', content_rowid='id', tokenize='unicode61'
);
"""

SEARCH = """
SELECT issues.journal, pages.issue_id AS issue, pages.journal_page,
       pages.journal_page_source, pages.pdf_page, NULLIF(pages.page_side, '') AS page_side,
       issues.source_url || '#page=' || pages.pdf_page AS url,
       snippet(page_search, 0, '[', ']', ' … ', 28) AS snippet
FROM page_search
JOIN pages ON pages.id = page_search.rowid
JOIN issues ON issues.id = pages.issue_id
WHERE page_search MATCH :query
  AND (:issue IS NULL OR pages.issue_id = :issue)
ORDER BY rank, pages.id
LIMIT :limit
"""


def page_rows(path, issue):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            if page["issue"] != issue:
                raise ValueError(f"{path.name} contains a page from issue {page['issue']}")
            yield (
                issue, page["pdf_page"], page.get("page_side") or "",
                page.get("pdf_label"), page.get("journal_page"),
                page.get("journal_page_source"), page["text_source"], page["text"],
            )


def build_index(database=DATABASE):
    with (DATA / "sources.tsv").open(encoding="utf-8", newline="") as stream:
        issues = list(csv.DictReader(stream, delimiter="\t"))
    if not issues:
        raise ValueError("No issues in data/sources.tsv")

    with NamedTemporaryFile(dir=database.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            with connection:
                for entry in issues:
                    issue = entry["issue"]
                    start, _, end = issue.partition("-")
                    last_year = int(start[:2] + end) if end else int(start)
                    connection.execute(
                        "INSERT INTO issues VALUES (?, ?, ?, ?, ?)",
                        (issue, "Canadian Alpine Journal", int(start), last_year, entry["source_url"]),
                    )
                    inserted = connection.executemany(
                        """INSERT INTO pages (
                            issue_id, pdf_page, page_side, pdf_label, journal_page,
                            journal_page_source, text_source, text
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        page_rows(DATA / "ocr" / f"{issue}.jsonl", issue),
                    )
                    if not inserted.rowcount:
                        raise ValueError(f"No OCR records for {issue}")
                connection.execute("INSERT INTO page_search(page_search) VALUES ('rebuild')")
                connection.execute("INSERT INTO page_search(page_search, rank) VALUES ('integrity-check', 1)")
            page_count = connection.execute("SELECT count(*) FROM pages").fetchone()[0]
        temporary.replace(database)
    finally:
        temporary.unlink(missing_ok=True)
    return len(issues), page_count


def search(query, *, issue=None, limit=20, database=DATABASE):
    # Quote each term or phrase so punctuation cannot become an FTS operator.
    terms = [part.strip('"') for part in re.findall(r'"[^"]*"|[^\s"]+', query)]
    terms = [part for part in terms if any(character.isalnum() for character in part)]
    if not terms:
        raise ValueError("Enter at least one keyword")
    if limit < 1:
        raise ValueError("Limit must be positive")
    if not database.is_file():
        raise ValueError("Search index missing. Run the build command first.")
    parameters = {"query": " AND ".join(f'"{term}"' for term in terms), "issue": issue, "limit": limit}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(SEARCH, parameters)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="Rebuild the SQLite file from the OCR records")
    query = commands.add_parser("search", help="Rank matching journal pages")
    query.add_argument("query", help='Keywords or quoted phrases, such as \'"Mount Logan"\'')
    query.add_argument("--issue", help="Restrict results to an issue ID")
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--json", action="store_true", help="Print results as JSON")
    args = parser.parse_args()
    try:
        if args.command == "build":
            issues, pages = build_index()
            print(f"Indexed {pages:,} pages across {issues} issues in {DATABASE.relative_to(DATA.parent)}")
            return
        results = search(args.query, issue=args.issue, limit=args.limit)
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
            print(f"{hit['journal']} {hit['issue']} · {location}")
            print(" ".join(hit["snippet"].split()))
            print(hit["url"])
            print()


if __name__ == "__main__":
    main()
