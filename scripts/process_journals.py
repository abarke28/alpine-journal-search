"""Extract page-level journal text and page references."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import unicodedata

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FOLIO = re.compile(r"[1-9][0-9]{0,3}")
ROMAN_VALUES = (("x", 10), ("ix", 9), ("v", 5), ("iv", 4), ("i", 1))
JOURNAL = re.compile(r"\b(?:alpine journal|journal alpin|caj)\b", re.I)


def roman(number):
    label = ""
    for symbol, value in ROMAN_VALUES:
        count, number = divmod(number, value)
        label += symbol * count
    return label


ROMAN_FOLIOS = {roman(number): number for number in range(1, 40)}


def normalized(text):
    return unicodedata.normalize("NFC", text.replace("\u00ad", "")).strip()


def embedded_lines(page, clip):
    for block in page.get_text("dict", clip=clip, flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block["lines"]:
            yield line["bbox"], "".join(span["text"] for span in line["spans"]).strip()


def recognize(page, clip):
    from Foundation import NSData
    from Vision import VNImageRequestHandler, VNRecognizeTextRequest

    pixmap = page.get_pixmap(dpi=210, colorspace=pymupdf.csGRAY, clip=clip)
    png = pixmap.tobytes("png")
    data = NSData.dataWithBytes_length_(png, len(png))
    handler = VNImageRequestHandler.alloc().initWithData_options_(data, None)
    request = VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(0)
    request.setRecognitionLanguages_(["en-US", "fr-FR"])
    success, error = handler.performRequests_error_([request], None)
    if not success:
        raise RuntimeError(str(error))
    lines = []
    for result in request.results() or []:
        candidates = result.topCandidates_(1)
        if candidates:
            rect = result.boundingBox()
            x, y = rect.origin
            width, height = rect.size
            width_points = clip.width if clip is not None else page.rect.width
            box = (x * width_points, (1 - y - height) * page.rect.height,
                   (x + width) * width_points, (1 - y) * page.rect.height)
            lines.append((box, candidates[0].string()))
    return lines


def is_spread(rect):
    return rect.width > 1.55 * rect.height


def page_regions(page, spread_edition):
    rect = page.rect
    if not spread_edition or not is_spread(rect):
        return [(None, None)]
    middle = (rect.x0 + rect.x1) / 2
    return [
        ("left", pymupdf.Rect(rect.x0, rect.y0, middle, rect.y1)),
        ("right", pymupdf.Rect(middle, rect.y0, rect.x1, rect.y1)),
    ]


def folio_candidates(lines, height):
    candidates = set()
    for (_, top, _, bottom), line in lines:
        if top > height * 0.10 and bottom < height * 0.90:
            continue
        tokens = [line]
        if JOURNAL.search(line):
            tokens.extend((line.split()[0], line.split()[-1]))
        for token in tokens:
            if FOLIO.fullmatch(token) and int(token) < 1800:
                candidates.add(("decimal", int(token)))
            elif token.lower() in ROMAN_FOLIOS:
                candidates.add(("roman", ROMAN_FOLIOS[token.lower()]))
    return candidates


def assign_folios(pages, candidates):
    # Repeated offsets distinguish printed folios from incidental margin text.
    # Keep separate runs when nearby evidence for the offset drops out.
    offsets = defaultdict(list)
    for position, numbers in enumerate(candidates, 1):
        for style, number in sorted(numbers):
            runs = offsets[style, number - position]
            if not runs or position - runs[-1][-1] > 15:
                runs.append([])
            runs[-1].append(position)

    runs = [(style, offset, anchors) for (style, offset), groups in offsets.items()
            for anchors in groups if len(anchors) >= (2 if style == "roman" else 3)]
    for style, offset, anchors in sorted(runs, key=lambda run: -len(run[2])):
        detected_pages = set(anchors)
        for index in range(anchors[0], anchors[-1] + 1):
            page = pages[index - 1]
            if page["journal_page"] is not None:
                continue
            number = index + offset
            page["journal_page"] = roman(number) if style == "roman" else str(number)
            page["journal_page_source"] = "printed" if index in detected_pages else "inferred"


def process(pdf, source_url):
    pages = []
    candidates = []
    with pymupdf.open(pdf) as document:
        if document.is_encrypted or not len(document):
            raise ValueError("PDF is locked or empty")
        has_pdf_labels = bool(document.get_page_labels())
        spread_edition = sum(is_spread(page.rect) for page in document) > len(document) / 2
        for page in document:
            for side, clip in page_regions(page, spread_edition):
                text = normalized(page.get_text(sort=True, clip=clip))
                method = "embedded"
                if text:
                    lines = embedded_lines(page, clip)
                else:
                    lines = recognize(page, clip)
                    text = normalized("\n".join(line for _, line in lines))
                    method = "ocr" if text else "none"
                candidates.append(folio_candidates(lines, page.rect.height))
                record = {
                    "issue": pdf.stem,
                    "pdf_page": page.number + 1,
                    "pdf_label": (page.get_label() or None) if has_pdf_labels else None,
                    "journal_page": None,
                    "journal_page_source": None,
                    "source_url": source_url,
                    "text_source": method,
                    "text": text,
                }
                if side:
                    record["page_side"] = side
                pages.append(record)
        assign_folios(pages, candidates)
    return pages


def write_pages(output, pages):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            for page in pages:
                stream.write(json.dumps(page, ensure_ascii=False) + "\n")
            stream.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issues", nargs="*", help="Process only these issue IDs")
    args = parser.parse_args()

    with (DATA / "sources.tsv").open(encoding="utf-8", newline="") as stream:
        sources = {row["issue"]: row["source_url"] for row in csv.DictReader(stream, delimiter="\t")}
    output = DATA / "ocr"
    output.mkdir(exist_ok=True)
    pdfs = sorted((DATA / "raw").glob("*.pdf"))
    missing = set(args.issues) - {pdf.stem for pdf in pdfs}
    if missing or not pdfs:
        parser.error("Missing PDFs: " + (", ".join(sorted(missing)) or "data/raw is empty"))

    for pdf in pdfs:
        if args.issues and pdf.stem not in args.issues:
            continue
        pages = process(pdf, sources.get(pdf.stem))
        write_pages(output / f"{pdf.stem}.jsonl", pages)
        labeled = sum(page["journal_page"] is not None for page in pages)
        print(f"{pdf.stem}: {len(pages)} pages, {labeled} with journal page labels", flush=True)


if __name__ == "__main__":
    main()
