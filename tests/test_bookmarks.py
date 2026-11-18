import concurrent.futures
import json
import signal
import subprocess
import sys
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from bookmarks.__main__ import SAMPLE
from bookmarks.engine import MAX_BYTES, Index, parse_export, query_terms, safe_url, tokens
from bookmarks.store import Library


def export(body):
    return f"<!DOCTYPE NETSCAPE-Bookmark-file-1><DL><p>{body}</DL>".encode()


class EngineTests(unittest.TestCase):
    def test_T3_01_nested_duplicate_malformed(self):
        raw = export("""
            <DT><H3>Reading</H3><DL><p><DT><H3>Research</H3><DL><p>
            <DT><A HREF="https://fiction.example/study">Caf&eacute; &amp; study</A>
            <DT><A HREF="https://fiction.example/study">Duplicate</A>
            <DT><A HREF="javascript:alert(1)">Unsupported</A>
            <DT><A>No href</A><DT><A HREF="https://fiction.example/open">Unclosed
            </DL></DL><DT><A HREF="https://fiction.example/root"></A>
        """)
        records, duplicates, skipped = parse_export(raw)
        self.assertEqual((len(records), duplicates, skipped), (2, 1, 3))
        self.assertEqual(records[0].folder, ("Reading", "Research"))
        self.assertEqual(records[0].title, "Café & study")
        self.assertEqual(records[1].folder, ())
        self.assertEqual(records[1].title, records[1].url)

    def test_T3_02_and_or_absent_and_folder(self):
        index = Index(parse_export(SAMPLE.read_bytes())[0])
        self.assertEqual(index.search(("design", "absent"), "and")[0], [])
        self.assertEqual(index.search(("design", "absent"), "or")[0], [0, 1, 2, 5])
        self.assertEqual(index.search(("json", "design"), "or", ("Tools",))[0], [11])

    def test_T3_03_ties_and_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "library.json"
            library = Library(path)
            parsed = parse_export(SAMPLE.read_bytes())
            self.assertEqual(library.merge(*parsed)["added"], 12)
            self.assertEqual(library.merge(*parsed)["duplicates"], 12)
            original_bytes = path.read_bytes()
            index = library.index
            library.rebuild()
            self.assertEqual(library.index.postings, index.postings)
            self.assertEqual(library.index.search(("design",), "and")[0], [0, 1, 2, 5])
            self.assertEqual(path.read_bytes(), original_bytes)
            self.assertEqual(Library(path).index.records, index.records)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_T3_04_query_validation_and_unicode(self):
        self.assertEqual(tokens("Straße–CAFÉ_中文42"), ["strasse", "café", "中文42"])
        self.assertEqual(query_terms("CaFÉ + café…", "and"), ("café",))
        for query, mode in [("", "and"), ("___!", "or"), ("a" * 257, "and"), ("ok", "xor")]:
            with self.subTest(query=query, mode=mode), self.assertRaises(ValueError):
                query_terms(query, mode)

    def test_T3_05_offline_rank_explanation(self):
        with patch("socket.create_connection", side_effect=AssertionError("outgoing connection")), \
             patch("socket.socket", side_effect=AssertionError("socket creation")):
            raw = SAMPLE.read_bytes()
            index = Index(parse_export(raw)[0])
            ids, scores = index.search(("design",), "and")
            self.assertEqual(ids, [0, 1, 2, 5])
            self.assertEqual(scores[0], {"design": 3})
            self.assertEqual(scores[5], {"design": 2})

    def test_reject_invalid_export(self):
        samples = [b"<html>hello</html>", b"\xff", export("<p>no entries"),
                   b" " * (MAX_BYTES + 1), export("<DL>" * 33)]
        for raw in samples:
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                parse_export(raw)

    def test_url_policy(self):
        for url in ["file:///tmp/test", "javascript:bad", "https://name:pw@site.example/",
                    "https://site.example:wrong", "https://", "https://site.example/\r",
                    "https://site.example\\path", "https://[bad/"]:
            with self.subTest(url=url):
                self.assertFalse(safe_url(url))
        self.assertTrue(safe_url("HTTPS://fiction.example/a?b=1#page"))

    def test_failed_write_and_rebuild_preserve_live_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "library.json"
            library = Library(path)
            library.merge(*parse_export(SAMPLE.read_bytes()))
            before = path.read_bytes()
            with patch("bookmarks.store.os.replace", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    library.merge(*parse_export(export('<A HREF="https://new.example">New</A>')))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(len(list(path.parent.iterdir())), 1)
            self.assertEqual(len(library.index.records), 12)
            path.write_text('{"version": 2, "bookmarks": []}')
            with self.assertRaises(ValueError):
                library.rebuild()
            self.assertEqual(len(library.index.records), 12)
            with self.assertRaises(ValueError):
                Library(path)
            path.write_bytes(before)
            library.rebuild()
            self.assertEqual(len(library.index.records), 12)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.json"
        self.addCleanup(self.stop_server)
        self.start_server()

    def start_server(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "bookmarks", "--port", "0", "--data", str(self.path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        line = self.process.stdout.readline()
        if not line:
            self.fail(self.process.stderr.read())
        self.port = int(line.split(":")[-1].split()[0])

    def stop_server(self):
        self.process.send_signal(signal.SIGINT)
        self.process.communicate(timeout=10)

    def request(self, method, path, body=None, headers=None):
        call = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            call.request(method, path, body, headers or {})
            response = call.getresponse()
            content = response.read()
            if response.getheader("Content-Type") == "application/json":
                content = json.loads(content)
            return response.status, content, dict(response.getheaders())
        finally:
            call.close()

    def post(self, action, body=None):
        return self.request("POST", "/api/" + action, body, {"X-Bookmark-Client": "local"})

    def test_system_import_search_recover_restart(self):
        self.assertEqual(self.request("GET", "/api/library")[1]["count"], 0)
        self.assertEqual(self.post("import", SAMPLE.read_bytes())[:2],
                         (200, {"added": 12, "duplicates": 0, "skipped": 0}))
        old = self.path.read_bytes()
        self.assertEqual(self.post("import", b"invalid")[0], 400)
        self.assertEqual(self.path.read_bytes(), old)
        self.assertEqual(self.post("sample")[1]["duplicates"], 12)
        self.assertEqual(self.post("rebuild")[1]["count"], 12)
        self.stop_server()
        self.start_server()
        query = urlencode({"q": "café", "mode": "or"})
        found = self.request("GET", "/api/search?" + query)[1]
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["results"][0]["matches"], {"café": 1})
        self.assertEqual(self.request("GET", "/api/search?q=")[0], 400)
        self.assertEqual(self.request("GET", "/api/search?page=-1")[0], 400)
        self.assertEqual(self.request("GET", "/api/search?mode=xor")[0], 400)
        self.assertEqual(self.request("GET", "/api/search?q=x&q=y")[0], 400)
        folder = next(row["id"] for row in self.request("GET", "/api/library")[1]["folders"]
                      if row["path"] == ["Reading", "Research"])
        self.assertEqual(self.request("GET", "/api/search?folder=" + folder)[1]["total"], 2)
        self.assertEqual(self.request("GET", "/api/search?folder=missing")[0], 400)

    def test_transport_and_privacy(self):
        status, content, headers = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Find what you saved", content)
        self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request("GET", "/sample.html")[0], 200)
        self.assertEqual(self.request("GET", "/data/bookmarks.json")[0], 404)
        self.assertEqual(self.request("GET", "/", headers={"Host": "fiction.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/sample")[0], 403)
        self.assertEqual(self.request("POST", "/api/sample", headers={
            "Origin": "https://fiction.example", "X-Bookmark-Client": "local",
        })[0], 403)
        self.assertEqual(self.post("missing")[0], 404)
        self.assertEqual(self.request("POST", "/api/import", headers={
            "Content-Length": str(MAX_BYTES + 1), "X-Bookmark-Client": "local",
        })[0], 413)
        self.assertEqual(self.request("GET", "/api/library")[1]["count"], 0)

    def test_pagination(self):
        html = export("".join(
            f'<DT><A HREF="https://page.example/{i}">Page {i}</A>' for i in range(30)
        ))
        self.assertEqual(self.post("import", html)[1]["added"], 30)
        first = self.request("GET", "/api/search?q=page")[1]
        last = self.request("GET", "/api/search?q=page&page=2")[1]
        self.assertEqual((first["pages"], first["total"], len(first["results"])), (2, 30, 24))
        self.assertEqual(len(last["results"]), 6)
        self.assertEqual(last["results"][0]["title"], "Page 24")

    def test_concurrent_imports_and_exclusive_store(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            reports = list(pool.map(lambda _: self.post("sample")[1], range(4)))
        self.assertEqual(sorted(report["added"] for report in reports), [0, 0, 0, 12])
        self.assertEqual(self.request("GET", "/api/library")[1]["count"], 12)
        second = subprocess.run(
            [sys.executable, "-m", "bookmarks", "--port", "0", "--data", str(self.path)],
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(second.returncode, 1)
        self.assertIn("already open", second.stderr)
