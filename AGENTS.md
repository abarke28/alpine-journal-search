# Alpine Journal Search contributor notes

## Data and bootstrapping

- `data/journals.tsv` registers collections. Each collection uses `data/sources/<journal-id>.tsv`.
- Add one row per issue PDF. Use a stable issue ID made of lowercase letters, digits, and hyphens. Include a display label and publication years where known.
- Downloads, extracted JSONL, and the SQLite index are generated locally and ignored by Git. All PDFs live under `data/raw/<journal-id>/`. CAJ JSONL lives directly in `data/ocr/`, and other collections use journal ID subdirectories. For an existing corpus, move the CAJ PDFs from the top level of `data/raw/` to `data/raw/caj/` before running the downloader or server.
- Download and process one collection with `--journal`. The processor accepts issue IDs for targeted reprocessing. It prefers embedded text, then uses Apple Vision on macOS or RapidOCR on Windows. RapidOCR uses a bundled multilingual model covering English and French.
- Index individual VOC issues. Keep the club's combined volume bundle and printed index as supplemental references. The BCMC newsletter manifest omits the broken March 2003 and December 2014 downloads. [March 2003 listing](https://bcmc.ca/publications/newsletter/2003/bcmc-newsletter-march-2003) · [December 2014 archive](https://bcmc.ca/publications/newsletter/2014)

```sh
python scripts/download_journals.py --journal bcmc
python scripts/process_journals.py --journal bcmc
python scripts/search_journals.py build
```

`scripts/update_journals.py` checks forward from the newest issue in each manifest. BCMC uses the latest newsletter year and any newer years exposed by the club archive. VOC checks its listing and successive numbered PDFs. CAJ checks only newer official annual issue pages with publicly linked PDFs. The updater records an issue after its PDF and JSONL are ready, then rebuilds the index once. Use `--check` for discovery without writes.

## Index and page references

- Rebuild `data/journals.sqlite3` after editing the manifests or extracted text. SQLite FTS5 indexes page text in `page_search`. The `journals`, `issues`, and `pages` tables hold collection metadata and page text.
- The journal ID, issue ID, PDF page number, and spread side form the stable page key across rebuilds. A two-page spread has separate JSONL records with `page_side` set to `left` or `right`.
- Display `journal_page` when available and use the 1-based `pdf_page` as the jump target. `journal_page_source` distinguishes detected (`printed`) labels from inferred ones. Fall back to the PDF page number when the journal label is missing. `pdf_label` records the label embedded in the PDF, and `source_url` points to the original PDF.
- Search requires all separate keywords to match. Quoted text is a phrase. Relevance uses BM25. Date sorting keeps hits grouped by issue and uses publication year plus month and day where available.

```sh
python scripts/search_journals.py search '"Mount Logan"' --journal caj --issue 2024 --limit 5
python scripts/search_journals.py search 'Robson glacier' --json
```

## Browser reader

- `scripts/serve_journals.py` serves the plain HTML, CSS, and JavaScript in `web/`, the SQLite-backed search endpoints, and the local PDFs. The BCMC checkbox covers both the journal and newsletter collections.
- The inline reader loads PDF.js from jsDelivr and uses the PDF text layer for highlights. OCR-only hits still open the matching PDF page. **Open PDF** links directly to the local file.
