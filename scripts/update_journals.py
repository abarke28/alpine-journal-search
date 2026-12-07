"""Discover and import new issues from the journal archives."""
import argparse
import csv
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

from download_journals import download
from journal_sources import DATA, corpus_dir, issue_metadata, journals, manifest_path, sources
from process_journals import process, write_pages
from search_journals import DATABASE, build_index

BCMC = "https://bcmc.ca/publications/"
VOC_ARCHIVE = "https://www.ubc-voc.com/members/vocj"
VOC_PDFS = "https://s3-us-west-2.amazonaws.com/ubc-vocj/"
CAJ_DOCUMENTS = "https://alpineclubofcanada.ca/document/"
HEADERS = {"User-Agent": "alpine-journal-search/1.0"}
UNAVAILABLE = (401, 403, 404, 410)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and (key == "href" and tag == "a" or key == "data-url" and tag == "button"):
                self.urls.append(value)


def archive_links(url):
    with urlopen(Request(url, headers=HEADERS), timeout=25) as response:
        current = response.geturl()
        parser = Links()
        parser.feed(response.read().decode("utf-8", errors="replace"))
    return current, list(dict.fromkeys(urljoin(current, link) for link in parser.urls))


def pdf_available(url):
    try:
        with urlopen(Request(url, headers=HEADERS, method="HEAD"), timeout=25) as response:
            return response.headers.get_content_type() == "application/pdf"
    except HTTPError as error:
        if error.code in UNAVAILABLE:
            return False
        raise


def entry(issue, url, label, start, end=None):
    return {
        "issue": issue, "source_url": url, "label": label,
        "year_start": start, "year_end": end if end is not None else start,
    }


def newest_year(records, journal):
    return max(year for row in records if (year := issue_metadata(row, journal)[3]) is not None)


def discover_bcmc(journal, records):
    newsletter = journal == "bcmc-newsletter"
    root = BCMC + ("newsletter" if newsletter else "the-bc-mountaineer")
    last_year = newest_year(records, journal)
    known = {row["issue"] for row in records}
    landing, links = archive_links(root)
    year_path = re.compile(rf"{re.escape(urlsplit(root).path)}/(\d{{4}})(?:/|$)")

    def year_of(url):
        parsed = urlsplit(url)
        match = year_path.fullmatch(parsed.path)
        return int(match[1]) if match and parsed.hostname in ("bcmc.ca", "www.bcmc.ca") else None

    years = {year for link in [landing, *links] if (year := year_of(link)) is not None}
    if not years:
        raise ValueError("The BCMC archive did not expose its year links.")
    # Check only the newest imported year and any newer years in the selector.
    for year in sorted(years):
        if year < last_year or not newsletter and year == last_year:
            continue
        issue_path = re.compile(rf"{re.escape(urlsplit(root).path)}/{year}/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/download)?/?$")
        year_links = links if year_of(landing) == year else archive_links(f"{root}/{year}")[1]
        candidates = {}
        for link in year_links:
            parsed = urlsplit(link)
            match = issue_path.fullmatch(parsed.path)
            if not match or parsed.hostname not in ("bcmc.ca", "www.bcmc.ca"):
                continue
            slug = match[1]
            issue = slug if newsletter else str(year)
            if issue in known:
                # The archive lists newest first. Older rows are outside the update window.
                if year == last_year:
                    break
                continue
            label = (slug.removeprefix("bcmc-newsletter-").replace("-", " ").title()
                     if newsletter else f"The B.C. Mountaineer {year}")
            candidates.setdefault(issue, entry(issue, f"{root}/{year}/{slug}/download", label, year))
        yield from reversed(candidates.values())


def discover_voc(records):
    last = max(int(row["issue"].removeprefix("vocj-")) for row in records)
    last_year = newest_year(records, "voc")
    try:
        _, links = archive_links(VOC_ARCHIVE)
    except HTTPError as error:
        if error.code not in UNAVAILABLE:
            raise
        links = []

    volumes = {}
    for url in links:
        parsed = urlsplit(url)
        match = re.fullmatch(r"(?:/ubc-vocj)?/VOCJ(\d+)\.pdf", parsed.path)
        if match and parsed.hostname in ("s3-us-west-2.amazonaws.com", "ubc-vocj.s3-us-west-2.amazonaws.com"):
            if (number := int(match[1])) > last:
                volumes[number] = url
    # When the club listing is unavailable or lags, try just the next volume.
    # Stop at the first unavailable numbered PDF.
    next_volume = max(volumes, default=last) + 1
    while True:
        url = f"{VOC_PDFS}VOCJ{next_volume:02}.pdf"
        if not pdf_available(url):
            break
        volumes[next_volume] = url
        next_volume += 1
    for number, url in sorted(volumes.items()):
        start = last_year + number - last - 1
        yield entry(f"vocj-{number:02}", url, f"Vol. {number} ({start}–{start + 1})", start, start + 1)


def discover_caj(records):
    last = newest_year(records, "caj")
    # Probe only the next annual issue pages. Import only PDFs linked by the publisher.
    for year in range(last + 1, date.today().year + 1):
        try:
            _, links = archive_links(f"{CAJ_DOCUMENTS}canadian-alpine-journal-{year}/")
        except HTTPError as error:
            if error.code in UNAVAILABLE:
                continue
            raise
        for url in links:
            link = urlsplit(url)
            name = unquote(link.path.rsplit("/", 1)[-1]).lower()
            if (link.hostname in ("alpineclubofcanada.ca", "www.alpineclubofcanada.ca")
                    and name.endswith(".pdf") and str(year) in name
                    and (name.startswith(("caj", str(year))) or "alpine-journal" in name)):
                yield entry(str(year), url, str(year), year)
                break


DISCOVER = {
    "caj": discover_caj,
    "bcmc": lambda rows: discover_bcmc("bcmc", rows),
    "bcmc-newsletter": lambda rows: discover_bcmc("bcmc-newsletter", rows),
    "voc": discover_voc,
}


def record_issue(journal, row, data):
    path = manifest_path(journal, data)
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        fields = reader.fieldnames
        existing = list(reader)
    if any(item["issue"] == row["issue"] for item in existing):
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fields, delimiter="\t", lineterminator="\n", extrasaction="ignore")
            writer.writeheader()
            writer.writerows([*existing, row])
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def import_issue(journal, row, data=DATA):
    issue = issue_metadata(row, journal)[0]
    pdf = corpus_dir("raw", journal, data) / f"{issue}.pdf"
    ocr = corpus_dir("ocr", journal, data) / f"{issue}.jsonl"
    if not pdf.is_file():
        pdf.parent.mkdir(parents=True, exist_ok=True)
        download(row["source_url"], pdf)
    if not ocr.is_file():
        ocr.parent.mkdir(parents=True, exist_ok=True)
        write_pages(ocr, process(pdf, row["source_url"], journal))
    record_issue(journal, row, data)


def main():
    catalog = journals()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", choices=sorted(DISCOVER), help="Update only this collection")
    parser.add_argument("--check", action="store_true", help="List new issues without importing them")
    args = parser.parse_args()
    failed = False
    imported = 0
    for journal in (args.journal,) if args.journal else catalog:
        if journal not in DISCOVER:
            print(f"{journal}: no automatic source configured.")
            continue
        try:
            records = sources(journal)
            if not records:
                print(f"{journal}: add a seed issue to the manifest before updating.")
                continue
            rows = list(DISCOVER[journal](records))
        except (OSError, ValueError) as error:
            print(f"{journal}: archive check failed: {error}", file=sys.stderr)
            failed = True
            continue
        if not rows:
            print(f"{journal}: no newer PDF found in the public source checked.")
        for row in rows:
            print(f"{journal}/{row['issue']}: {row['source_url']}", flush=True)
            if args.check:
                continue
            try:
                import_issue(journal, row)
                imported += 1
            except (OSError, ValueError, RuntimeError) as error:
                print(f"{journal}/{row['issue']}: import failed: {error}", file=sys.stderr)
                failed = True
                # Keep the update cursor before a failed issue so the next run retries it.
                break
    if not args.check and (imported or not DATABASE.is_file()
                           or any(manifest_path(j).stat().st_mtime_ns > DATABASE.stat().st_mtime_ns for j in catalog)):
        try:
            issues, pages = build_index()
            print(f"Indexed {pages:,} pages across {issues:,} issues.")
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Index rebuild failed: {error}", file=sys.stderr)
            failed = True
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
