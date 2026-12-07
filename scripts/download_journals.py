"""Download the Canadian Alpine Journal PDFs listed in data/sources.tsv."""
import csv
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

DATA = Path(__file__).resolve().parents[1] / "data"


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
    raw = DATA / "raw"
    raw.mkdir(exist_ok=True)
    failures = []
    with (DATA / "sources.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            destination = raw / f'{row["issue"]}.pdf'
            if destination.exists():
                continue
            try:
                download(row["source_url"], destination)
                print(destination.name, flush=True)
            except (OSError, ValueError) as error:
                failures.append(destination.name)
                print(f"{destination.name}: {error}", flush=True)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
