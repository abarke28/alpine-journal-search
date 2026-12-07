"""Serve the local journal search and PDF reader."""
import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import re
from urllib.parse import parse_qs, urlsplit

from search_journals import DATA, DATABASE, search

WEB = DATA.parent / "web"
ASSETS = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js",
          "/pdf-highlights.js": "pdf-highlights.js"}
PDF = re.compile(r"/pdf/([0-9]{4}(?:-[0-9]{2})?)\.pdf")
BYTE_RANGE = re.compile(r"bytes=([0-9]*)-([0-9]*)")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.dispatch()

    def do_HEAD(self):
        self.dispatch()

    def dispatch(self):
        url = urlsplit(self.path)
        if url.path in ASSETS:
            path = WEB / ASSETS[url.path]
            self.send_bytes(path.read_bytes(), mimetypes.guess_type(path.name)[0] + "; charset=utf-8")
        elif url.path == "/api/search":
            self.search_results(parse_qs(url.query))
        elif match := PDF.fullmatch(url.path):
            self.send_pdf(match[1])
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def send_bytes(self, data, content_type, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def search_results(self, params):
        query = params.get("q", [""])[0]
        issue = params.get("issue", [""])[0] or None
        try:
            if len(query) > 300:
                raise ValueError("Use 300 characters or fewer.")
            hits = search(query, issue=issue, limit=50)
            for hit in hits:
                hit["pdf_url"] = f"/pdf/{hit['issue']}.pdf"
            payload = {"results": hits}
            status = HTTPStatus.OK
        except ValueError as error:
            payload = {"error": str(error)}
            status = HTTPStatus.BAD_REQUEST
        self.send_bytes(json.dumps(payload).encode(), "application/json", status)

    def send_pdf(self, issue):
        try:
            stream = (DATA / "raw" / f"{issue}.pdf").open("rb")
        except FileNotFoundError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        with stream:
            size = stream.seek(0, 2)
            start, end = 0, size - 1
            partial = self.headers.get("Range")
            if partial:
                match = BYTE_RANGE.fullmatch(partial)
                if match and match[1]:
                    start = int(match[1])
                    end = min(int(match[2]), end) if match[2] else end
                elif match and match[2]:
                    start = max(0, size - int(match[2]))
                else:
                    start = size
                if start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

            self.send_response(HTTPStatus.PARTIAL_CONTENT if partial else HTTPStatus.OK)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Accept-Ranges", "bytes")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            remaining = end - start + 1
            self.send_header("Content-Length", str(remaining))
            self.end_headers()
            if self.command == "HEAD":
                return
            stream.seek(start)
            try:
                while remaining:
                    chunk = stream.read(min(remaining, 65536))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not DATABASE.is_file():
        parser.error("Run python3 scripts/search_journals.py build first.")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Journal search running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
