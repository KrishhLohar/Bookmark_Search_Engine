# Architecture

![Architecture data flow](diagrams/architecture.png)

`HTMLParser` collects folders from nested definition lists and reads bookmark anchor text. It accepts a Netscape signature, ignores unrelated markup, and counts malformed and unsupported entries. Title, URL and every folder component contribute equally to search. `casefold()` precedes Unicode alphanumeric tokenization. Punctuation and underscores split tokens. Accents are preserved and combining marks act as boundaries. Queries use a single explicit mode for all terms, including any literal “AND” or “OR” entered as text.

A posting maps one term to document IDs and frequencies, inserted in ascending ID order. An ID is the bookmark's position in the persisted array. AND starts with the smallest posting and intersects the rest. OR unions all postings. Each candidate's score is the sum of frequencies of distinct matched terms. Results sort by descending score, then ascending document ID. A selected folder scopes search to the exact path, and the explanation shows each term's contribution.

Parsing and tokenization are linear in processed text. Index build is expected linear in token occurrences plus sorting distinct folder paths. Posting memory is proportional to distinct term/document pairs, plus the source records. For query terms with total posting length P, Q distinct query terms and M candidates, lookup is bounded by O(P + Q log Q + MQ + M log M) expected time, plus rendering one page. Sparse queries avoid traversing the full library. Dense queries can approach a scan's cost.

## Persistence

Schema 1 is an object with integer `version` and an ordered `bookmarks` array. Each record has a nonblank `title`, exact unique HTTP(S) `url` and a `folder` array. The first occurrence of an exact URL wins. The browser gets an in-memory snapshot for each request. Changes serialize inside a process and an advisory lock prevents two app processes from writing the same canonical data path. A write prepares the new index and JSON, syncs a private temporary file, and atomically replaces the old file. The index swaps only after replacement. A startup or rebuild recreates the index from validated JSON. Unsupported schema versions require migration or restoration before opening. Replace data files only while the app is stopped.

The file is the backup and restore unit. The index is derived state and needs no backup. JSON is readable local data and has no encryption layer.
