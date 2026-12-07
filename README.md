# Canadian Alpine Journal corpus

The source manifest lists 112 PDFs covering 1907–2024, including combined issues. PDFs are stored in `data/raw/`, and each issue has one UTF-8 JSON Lines file in `data/ocr/`. Both directories are local and ignored by Git.

## Rebuild on macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/download_journals.py
.venv/bin/python scripts/process_journals.py
```

Pass issue IDs to the processor to rebuild specific issues, for example `python scripts/process_journals.py 1907 1914-15`. It extracts embedded text and uses macOS Vision OCR on pages without a text layer.

## Page references

Each JSON line holds one page of text. In spread editions, a PDF page can contain two records distinguished by `page_side` (`left` or `right`). Use `issue` and `journal_page` in search results, with `pdf_page` as the 1-based jump target. `source_url` links to the original PDF and can be opened at `#page=<pdf_page>`. `pdf_label` records the PDF's internal page label when one exists.

`journal_page_source` indicates whether the page label was detected in a margin (`printed`) or inferred from a matching sequence on surrounding pages (`inferred`). These labels follow the digitized edition and may differ from a physical copy. A missing journal page label is stored as `null`, so search can fall back to the PDF page number.
