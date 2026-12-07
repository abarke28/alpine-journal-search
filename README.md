# Alpine Journal Search

Search mountaineering journals and open matching pages in the browser. The corpus includes the Canadian Alpine Journal, The B.C. Mountaineer, the BCMC Newsletter archive, and the Varsity Outdoor Club Journal.

## Quickstart

Use macOS or Windows with Python 3 and SQLite FTS5 support. The first run downloads several gigabytes of PDFs, then extracts the text and builds the index.
The downloader shows progress by journal and resumes by counting PDFs that are already on disk.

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

## Corpus

| Collection | Source manifest |
| --- | --- |
| Canadian Alpine Journal, 1907–2024 | [Manifest](data/sources/caj.tsv) |
| The B.C. Mountaineer, 1976–2019 | [Manifest](data/sources/bcmc.tsv) · [Club archive](https://bcmc.ca/publications/the-bc-mountaineer) |
| BCMC Newsletter, 1923–2026 archive holdings | [Manifest](data/sources/bcmc-newsletter.tsv) · [Club archive](https://bcmc.ca/publications/newsletter) |
| Varsity Outdoor Club Journal, volumes 1–60 and 62–63 | [Manifest](data/sources/voc.tsv) · [Club archive](https://www.ubc-voc.com/members/vocj) |

PDFs are stored in `data/raw/`, and each issue has one UTF-8 JSON Lines file in `data/ocr/`. Both directories are local and ignored by Git. The VOC manifest indexes individual issues. The club's combined volume bundle and printed index are supplemental references. VOC asks readers to refrain from distributing its journals. [VOC archive notice](https://www.ubc-voc.com/members/vocj)

The BCMC newsletter manifest excludes two archive entries with broken PDF links. [March 2003 listing](https://bcmc.ca/publications/newsletter/2003/bcmc-newsletter-march-2003) · [December 2014 archive](https://bcmc.ca/publications/newsletter/2014)

The processor extracts embedded text first. For pages without a text layer, it uses Apple Vision on macOS and RapidOCR on Windows. RapidOCR uses a bundled multilingual model that supports English and French. Pass issue IDs to reprocess specific issues, for example `python scripts/process_journals.py 1907 1914-15`.

## Page references

Each JSON line holds one page of text. In spread editions, a PDF page can contain two records distinguished by `page_side` (`left` or `right`). Use `issue` and `journal_page` in search results, with `pdf_page` as the 1-based jump target. `source_url` links to the original PDF and can be opened at `#page=<pdf_page>`. `pdf_label` records the PDF's internal page label when one exists.

`journal_page_source` indicates whether the page label was detected in a margin (`printed`) or inferred from a matching sequence on surrounding pages (`inferred`). These labels follow the digitized edition and may differ from a physical copy. A missing journal page label is stored as `null`, so search can fall back to the PDF page number.

## Keyword search

Build the local SQLite index from the OCR files with a Python build that includes SQLite FTS5.

```sh
python3 scripts/search_journals.py build
python3 scripts/search_journals.py search '"Mount Logan"' --issue 2024 --limit 5
python3 scripts/search_journals.py search 'Robson glacier' --json
```

Separate keywords must all match. Use double quotes inside the query for a phrase. Results are ranked by BM25 and include a snippet and a PDF link. Add `--json` for structured results.

The generated `data/journals.sqlite3` file is ignored by Git. Rebuild it after changing the OCR files or source manifests. The `journals`, `issues`, and `pages` tables hold the metadata and text, and `page_search` indexes the text. The journal ID, issue ID, PDF page number, and spread side together form a durable page key across rebuilds.

## Add BCMC issues

Add one row per PDF to [`data/sources/bcmc.tsv`](data/sources/bcmc.tsv). Use a stable issue ID such as `2024-03` or `vol-12-no-2` and fill in a display label and year fields where known. IDs use lowercase letters, digits, and hyphens. The downloader saves each PDF in `data/raw/bcmc/` under its issue ID, and extraction writes to `data/ocr/bcmc/`.

```sh
python scripts/download_journals.py --journal bcmc
python scripts/process_journals.py --journal bcmc
python scripts/search_journals.py build
python scripts/search_journals.py search 'glacier' --journal bcmc
```

Use the checkboxes below the browser search field to choose journals. BCMC includes both The B.C. Mountaineer and the newsletter archive. [`data/journals.tsv`](data/journals.tsv) lists the collections. Every collection uses a manifest at `data/sources/<journal-id>.tsv`. To add another collection, register its ID and name and create its manifest.

## Browser reader

The app uses plain HTML, CSS, and JavaScript. Search uses the existing SQLite index. Select a result to open its page in the inline reader, with page navigation and zoom. For two-page spreads, the reader opens on the matching side. The reader highlights keywords and quoted phrases when it can locate them in the PDF text layer. OCR-only matches still appear in search results and open at the matching page.

The inline reader loads [PDF.js](https://mozilla.github.io/pdf.js/) from jsDelivr. Journal PDFs are served from `data/raw/`. The **Open PDF** link opens the local file directly and also works if the PDF.js CDN is unavailable.
