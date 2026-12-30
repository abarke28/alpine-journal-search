# Alpine Journal Search

Search mountaineering journals by keyword or quoted phrase. Browse results by issue, sort by relevance or date, and open matching pages in the PDF reader.

## Quickstart

Use macOS or Windows with Python 3 and SQLite FTS5 support. The first run downloads several gigabytes of PDFs, then extracts the text and builds the index. The downloader shows progress by journal and resumes by counting PDFs that are already on disk.

### macOS

```sh
git clone https://github.com/abarke28/alpine-journal-search.git
cd alpine-journal-search
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Download the PDFs, extract page text, and build the search index.
python scripts/download_journals.py
python scripts/process_journals.py
python scripts/search_journals.py build

python scripts/serve_journals.py
```

### Windows (PowerShell)

```powershell
git clone https://github.com/abarke28/alpine-journal-search.git
cd alpine-journal-search
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/download_journals.py
.\.venv\Scripts\python.exe scripts/process_journals.py
.\.venv\Scripts\python.exe scripts/search_journals.py build
.\.venv\Scripts\python.exe scripts/serve_journals.py
```

Open <http://127.0.0.1:8000>. On later runs, repeat only the server command. If port 8000 is in use, add `--port 8765` and open <http://127.0.0.1:8765>.

To check for and import newer public issues, run `python scripts/update_journals.py` on macOS or `.\.venv\Scripts\python.exe scripts/update_journals.py` in PowerShell. Add `--check` to preview discoveries or `--journal bcmc-newsletter` to update one collection.

## Journal sources

| Collection | Archive | Download list |
| --- | --- | --- |
| Canadian Alpine Journal, 1907–2024 | [Alpine Club of Canada](https://alpineclubofcanada.ca/CAJ/) | [CAJ](data/sources/caj.tsv) |
| The B.C. Mountaineer, 1976–2019 | [BCMC journal archive](https://bcmc.ca/publications/the-bc-mountaineer) | [B.C. Mountaineer](data/sources/bcmc.tsv) |
| BCMC Newsletter, selected issues from 1923–2026 | [BCMC newsletter archive](https://bcmc.ca/publications/newsletter) | [BCMC Newsletter](data/sources/bcmc-newsletter.tsv) |
| Varsity Outdoor Club Journal, volumes 1–60 and 62–68 | [VOC journal archive](https://www.ubc-voc.com/members/vocj) | [VOC](data/sources/voc.tsv) |

VOC asks readers to refrain from distributing its journals. [VOC archive notice](https://www.ubc-voc.com/members/vocj)

## Local Docker proxy

With the index built and the sibling local-reverse-proxy stack running,
run `docker compose up -d` here and open http://journals.localhost.
The container serves the existing data read-only. Run updates on the host
using the instructions above. Restart after Python changes with
`docker compose restart web`.
