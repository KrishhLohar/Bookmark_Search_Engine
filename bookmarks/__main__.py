"""Run the loopback-only bookmark application."""

import argparse
import json
import math
import socket
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .engine import MAX_BYTES, parse_export, query_terms
from .store import Library


ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "fixtures" / "bookmarks.html"
PAGE_SIZE = 24
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.png": ("favicon.png", "image/png"),
    "/sample.html": ("../fixtures/bookmarks.html", "application/octet-stream"),
}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_):
        # Paths can contain private search terms.
        pass

    def reply(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-DNS-Prefetch-Control", "off")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        ))
        if content_type == "application/octet-stream":
            self.send_header("Content-Disposition", 'attachment; filename="sample-bookmarks.html"')
        self.end_headers()
        self.wfile.write(content)

    def json(self, payload, status=200):
        self.reply(status, json.dumps(payload).encode(), "application/json")

    def local_request(self):
        host = self.server.server_address
        expected = f"{host[0]}:{host[1]}"
        origin = self.headers.get("Origin")
        if self.headers.get_all("Host") != [expected] or origin not in {None, f"http://{expected}"}:
            self.json({"error": "Open this application using its printed local address."}, 403)
            return False
        return True

    def target(self):
        target = urlsplit(self.path)
        if len(self.path) > 8192 or target.netloc or target.scheme:
            raise ValueError("Invalid request URL.")
        return target

    def do_GET(self):
        if not self.local_request():
            return
        try:
            target = self.target()
            if target.path in ASSETS:
                name, kind = ASSETS[target.path]
                self.reply(200, (ROOT / "static" / name).read_bytes(), kind)
            elif target.path == "/api/library":
                index = self.server.library.index
                self.json({
                    "count": len(index.records),
                    "terms": len(index.postings),
                    "folders": [
                        {"id": key, "path": path, "count": index.folders[path]}
                        for key, path in index.folder_ids.items()
                    ],
                })
            elif target.path == "/api/search":
                self.search(target.query)
            else:
                self.json({"error": "Page not found."}, 404)
        except ValueError as error:
            self.json({"error": str(error)}, 400)

    def search(self, query):
        args = parse_qs(query, keep_blank_values=True, max_num_fields=4)
        if any(len(items) != 1 for items in args.values()) or args.keys() - {"q", "mode", "folder", "page"}:
            raise ValueError("Provide at most one value per search option.")
        text = args.get("q", [None])[0]
        mode = args.get("mode", ["and"])[0]
        if mode not in {"and", "or"}:
            raise ValueError("Choose AND or OR.")
        index = self.server.library.index
        key = args.get("folder", [None])[0]
        folder = index.folder_ids.get(key)
        if key is not None and folder is None:
            raise ValueError("Choose a folder in the current library.")
        page = args.get("page", ["1"])[0]
        if not page.isascii() or not page.isdecimal() or len(page) > 5 or int(page) < 1:
            raise ValueError("Choose a positive page number.")
        page = int(page)
        if text is None:
            ids = [doc_id for doc_id, record in enumerate(index.records)
                   if folder is None or record.folder == folder]
            scores = {}
            terms = ()
        else:
            terms = query_terms(text, mode)
            ids, scores = index.search(terms, mode, folder)
        start = (page - 1) * PAGE_SIZE
        results = []
        for doc_id in ids[start:start + PAGE_SIZE]:
            match = scores.get(doc_id, {})
            results.append({
                **asdict(index.records[doc_id]), "score": sum(match.values()), "matches": match,
            })
        self.json({
            "results": results, "total": len(ids), "page": page, "terms": terms,
            "pages": max(1, math.ceil(len(ids) / PAGE_SIZE)),
        })

    def do_POST(self):
        if not self.local_request():
            return
        if self.headers.get("X-Bookmark-Client") != "local":
            self.json({"error": "Use the bookmark application to make changes."}, 403)
            return
        try:
            path = self.target().path
            if path == "/api/import":
                length = self.headers.get_all("Content-Length", [])
                if (len(length) != 1 or not length[0].isascii() or not length[0].isdecimal()
                        or len(length[0]) > 8 or self.headers.get("Transfer-Encoding")):
                    raise ValueError("Choose a bookmark file with a valid size.")
                size = int(length[0])
                if size > MAX_BYTES:
                    self.json({"error": "Choose a file no larger than 8 MiB."}, 413)
                    return
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("The file read was interrupted. Choose the file again.")
                parsed = parse_export(raw)
                with self.server.write_lock:
                    report = self.server.library.merge(*parsed)
                self.json(report)
            elif path == "/api/sample":
                parsed = parse_export(SAMPLE.read_bytes())
                with self.server.write_lock:
                    report = self.server.library.merge(*parsed)
                self.json(report)
            elif path == "/api/rebuild":
                with self.server.write_lock:
                    self.server.library.rebuild()
                    count = len(self.server.library.index.records)
                self.json({"count": count})
            else:
                self.json({"error": "Action not found."}, 404)
        except ValueError as error:
            self.json({"error": str(error)}, 400)
        except socket.timeout:
            self.close_connection = True
        except OSError:
            self.json({"error": "Could not access the local library file. Check folder permissions and retry."}, 500)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8763)
    parser.add_argument("--data", type=Path, default=Path("data/bookmarks.json"))
    parser.add_argument("--sample", action="store_true", help="Merge the synthetic sample before launch.")
    args = parser.parse_args()

    import fcntl

    try:
        args.data = args.data.resolve()
        args.data.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = args.data.resolve().with_name(args.data.name + ".lock")
        with lock_path.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                parser.exit(1, "This library is already open in another bookmark server.\n")
            with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
                server.write_lock = Lock()
                server.library = Library(args.data)
                if args.sample:
                    server.library.merge(*parse_export(SAMPLE.read_bytes()))
                print(f"Open http://127.0.0.1:{server.server_port} (Ctrl+C to stop)", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(1, f"Launch failed: {error}\n")


if __name__ == "__main__":
    main()
