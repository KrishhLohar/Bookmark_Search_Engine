"""Parse bookmark exports and search deterministic term-frequency postings."""

import re
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
import json
from urllib.parse import urlsplit


MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 20_000
MAX_TEXT = 8192
MAX_DEPTH = 32
MAX_QUERY = 256
TOKENS = re.compile(r"[^\W_]+")


def tokens(text):
    return TOKENS.findall(text.casefold())


@dataclass(frozen=True)
class Bookmark:
    title: str
    url: str
    folder: tuple[str, ...]


def safe_url(url):
    if not url or len(url) > MAX_TEXT:
        return False
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        return False
    if "\\" in url:
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port
        return (
            parts.scheme in {"http", "https"}
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        return False


class ExportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.signature = False
        self.lists = []
        self.seen_list = False
        self.pending_folder = None
        self.capture = None
        self.parts = []
        self.records = []
        self.urls = set()
        self.duplicates = 0
        self.skipped = 0

    def handle_decl(self, decl):
        self.signature |= decl.strip().upper() == "DOCTYPE NETSCAPE-BOOKMARK-FILE-1"

    def handle_starttag(self, tag, attrs):
        if tag in {"dt", "dl", "a", "h3", "dd", "hr"}:
            self.abandon_capture()
        if tag == "dl":
            self.seen_list = True
            if len(self.lists) >= MAX_DEPTH + 1:
                raise ValueError("Folder nesting exceeds 32 levels.")
            self.lists.append(self.pending_folder)
            self.pending_folder = None
        elif self.lists and tag in {"h3", "a"}:
            self.pending_folder = None
            self.capture = tag
            self.parts = []
            self.url = (dict(attrs).get("href") or "").strip()
        elif tag in {"dt", "hr"}:
            self.pending_folder = None

    def handle_data(self, data):
        if self.capture:
            self.parts.append(data)

    def abandon_capture(self):
        if self.capture == "a":
            self.skipped += 1
        self.capture = None

    def handle_endtag(self, tag):
        if tag == "dl":
            self.abandon_capture()
            if self.lists:
                self.lists.pop()
            self.pending_folder = None
        elif self.capture and tag == self.capture:
            text = " ".join("".join(self.parts).split())
            self.capture = None
            if tag == "h3":
                self.pending_folder = (text or "Untitled folder")[:256]
            elif not safe_url(self.url) or len(text) > MAX_TEXT:
                self.skipped += 1
            elif self.url in self.urls:
                self.duplicates += 1
            else:
                if len(self.records) >= MAX_RECORDS:
                    raise ValueError("This export exceeds the 20,000-bookmark limit.")
                self.urls.add(self.url)
                path = tuple(part for part in self.lists if part is not None)
                self.records.append(Bookmark(text or self.url, self.url, path))


def parse_export(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose an HTML export no larger than 8 MiB.")
    try:
        html = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Choose a Netscape bookmark export saved as UTF-8.") from None
    parser = ExportParser()
    try:
        parser.feed(html)
        parser.close()
    except AssertionError:
        raise ValueError("The bookmark export contains malformed HTML.") from None
    parser.abandon_capture()
    if not parser.signature or not parser.seen_list:
        raise ValueError("Choose a Netscape HTML bookmark export from your browser.")
    if not parser.records:
        raise ValueError("No valid HTTP or HTTPS bookmarks were found in this export.")
    return parser.records, parser.duplicates, parser.skipped


def frequencies(bookmark):
    return Counter(tokens(" ".join((bookmark.title, bookmark.url, *bookmark.folder))))


def query_terms(query, mode):
    if mode not in {"and", "or"}:
        raise ValueError("Choose AND or OR.")
    if len(query) > MAX_QUERY:
        raise ValueError("Use a query of at most 256 characters.")
    terms = tuple(dict.fromkeys(tokens(query)))
    if not terms:
        raise ValueError("Enter at least one letter or number to search.")
    return terms


class Index:
    def __init__(self, records):
        self.records = tuple(records)
        self.postings = {}
        self.folders = Counter()
        for doc_id, record in enumerate(self.records):
            self.folders[record.folder] += 1
            for term, count in frequencies(record).items():
                self.postings.setdefault(term, {})[doc_id] = count

        self.folder_ids = {
            sha256(json.dumps(path).encode()).hexdigest(): path for path in sorted(self.folders)
        }

    def rank(self, scores):
        return sorted(scores, key=lambda doc_id: (-sum(scores[doc_id].values()), doc_id))

    def search(self, terms, mode, folder=None):
        postings = {term: self.postings.get(term, {}) for term in terms}
        ordered = sorted(postings.values(), key=len)
        if mode == "and":
            candidates = set(ordered[0])
            for posting in ordered[1:]:
                candidates.intersection_update(posting.keys())
                if not candidates:
                    break
        else:
            candidates = set().union(*(posting.keys() for posting in ordered))
        scores = {}
        for doc_id in candidates:
            if folder is None or self.records[doc_id].folder == folder:
                scores[doc_id] = {
                    term: posting[doc_id] for term, posting in postings.items() if doc_id in posting
                }
        return self.rank(scores), scores
