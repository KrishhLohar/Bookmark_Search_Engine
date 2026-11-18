"""Versioned JSON records, atomic replacement, and an in-memory index."""

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from .engine import MAX_DEPTH, MAX_RECORDS, MAX_TEXT, Bookmark, Index, safe_url


MAX_LIBRARY_BYTES = 24 * 1024 * 1024


def read_records(path):
    if not path.exists():
        return []
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_LIBRARY_BYTES + 1)
        if len(raw) > MAX_LIBRARY_BYTES:
            raise ValueError
        payload = json.loads(raw.decode("utf-8"))
        if type(payload["version"]) is not int or payload["version"] != 1:
            raise ValueError
        rows = payload["bookmarks"]
        if not isinstance(rows, list) or len(rows) > MAX_RECORDS:
            raise ValueError
        records = []
        urls = set()
        for row in rows:
            title, url, folder = row["title"], row["url"], row["folder"]
            if (
                not isinstance(title, str) or not title.strip() or len(title) > MAX_TEXT
                or not isinstance(url, str) or not safe_url(url) or url in urls
                or not isinstance(folder, list) or len(folder) > MAX_DEPTH
                or any(not isinstance(part, str) or not part.strip() or len(part) > 256 for part in folder)
            ):
                raise ValueError
            for text in (title, url, *folder):
                text.encode("utf-8")
            urls.add(url)
            records.append(Bookmark(title, url, tuple(folder)))
        return records
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Library JSON is invalid. Restore a backup or launch with a fresh data path.") from error


class Library:
    def __init__(self, path):
        self.path = path
        self.index = Index(read_records(path))

    def rebuild(self):
        self.index = Index(read_records(self.path))

    def merge(self, records, duplicates, skipped):
        known = {record.url for record in self.index.records}
        additions = [record for record in records if record.url not in known]
        duplicates += len(records) - len(additions)
        if len(known) + len(additions) > MAX_RECORDS:
            raise ValueError("This import would exceed the library limit of 20,000 bookmarks.")
        if additions:
            combined = (*self.index.records, *additions)
            payload = {"version": 1, "bookmarks": [asdict(record) for record in combined]}
            encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
            if len(encoded) > MAX_LIBRARY_BYTES:
                raise ValueError("This import would exceed the 24 MiB library limit.")
            index = Index(combined)
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as output:
                    temporary = output.name
                    output.write(encoded)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, self.path)
            finally:
                if temporary is not None:
                    Path(temporary).unlink(missing_ok=True)
            self.index = index
        return {"added": len(additions), "duplicates": duplicates, "skipped": skipped}
