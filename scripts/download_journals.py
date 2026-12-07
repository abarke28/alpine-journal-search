"""Download the PDFs listed in the journal source manifests."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from tqdm import tqdm

from journal_sources import corpus_dir, issue_metadata, journals, sources


def download(url, destination):
    request = Request(url, headers={"User-Agent": "alpine-journal-search/1.0"})
    with urlopen(request, timeout=90) as response:
        header = response.read(5)
        if header != b"%PDF-":
            raise ValueError(f"Expected a PDF from {url}")
        with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(header)
                shutil.copyfileobj(response, stream)
                stream.close()
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)


def main():
    catalog = journals()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", choices=catalog, help="Download only this journal")
    args = parser.parse_args()

    failures = []
    for journal in [args.journal] if args.journal else catalog:
        raw = corpus_dir("raw", journal)
        raw.mkdir(parents=True, exist_ok=True)
        entries = sources(journal)
        with tqdm(total=len(entries), desc=catalog[journal], unit="issue", dynamic_ncols=True) as progress:
            for row in entries:
                issue, _, _, _ = issue_metadata(row, journal)
                destination = raw / f"{issue}.pdf"
                if not destination.exists():
                    try:
                        download(row["source_url"], destination)
                    except (OSError, ValueError) as error:
                        failures.append(destination)
                        tqdm.write(f"{journal}/{destination.name}: {error}", file=sys.stderr)
                        continue
                progress.update()
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
