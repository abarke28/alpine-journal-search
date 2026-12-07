"""Journal identifiers, source manifests, and local corpus paths."""
import csv
from pathlib import Path
import re

DATA = Path(__file__).resolve().parents[1] / "data"
IDENTIFIER = r"[a-z0-9]+(?:-[a-z0-9]+)*"
DEFAULT_JOURNAL = "caj"


def tsv_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def journals(data=DATA):
    result = {}
    for row in tsv_rows(data / "journals.tsv"):
        journal = row["id"]
        if not re.fullmatch(IDENTIFIER, journal) or journal in result:
            raise ValueError(f"Invalid or duplicate journal ID: {journal}")
        result[journal] = row["name"]
    return result


def manifest_path(journal, data=DATA):
    return data / "sources" / f"{journal}.tsv"


def sources(journal, data=DATA):
    return tsv_rows(manifest_path(journal, data))


def corpus_dir(kind, journal, data=DATA):
    directory = data / kind
    return directory if kind == "ocr" and journal == DEFAULT_JOURNAL else directory / journal


def issue_metadata(row, journal):
    issue = row["issue"]
    if not re.fullmatch(IDENTIFIER, issue):
        raise ValueError(f"Invalid issue ID: {issue}")
    start = int(row["year_start"]) if row.get("year_start") else None
    end = int(row["year_end"]) if row.get("year_end") else None
    # The original CAJ manifest encodes publication years in its issue IDs.
    if journal == DEFAULT_JOURNAL:
        year = re.fullmatch(r"([0-9]{4})(?:-([0-9]{2}))?", issue)
        if year:
            start = start if start is not None else int(year[1])
            if end is None and year[2]:
                end = int(year[1][:2] + year[2])
    if end is None:
        end = start
    if start is not None and end < start:
        raise ValueError(f"Invalid publication year range for {journal}/{issue}")
    return issue, row.get("label") or issue, start, end
