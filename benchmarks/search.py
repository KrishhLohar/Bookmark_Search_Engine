"""Compare lookup with a pretokenized scan using identical scoring and output."""

import json
import platform
import random
import statistics
import sys
import timeit

from bookmarks.engine import Bookmark, Index, frequencies


def fixture():
    randomizer = random.Random(3)
    return [
        Bookmark(
            f"Reference {'rare' if i % 109 == 0 else ''} topic{randomizer.randrange(500)}",
            f"https://catalog.example/resources/{i}",
            (f"Collection {i % 24}",),
        )
        for i in range(20_000)
    ]


def scan(index, counters, terms, mode):
    scores = {}
    for doc_id, counter in enumerate(counters):
        match = {term: counter[term] for term in terms if term in counter}
        if match and (mode == "or" or len(match) == len(terms)):
            scores[doc_id] = match
    return index.rank(scores), scores


def millis(call, number):
    return round(statistics.median(timeit.repeat(call, number=number, repeat=7)) * 1000 / number, 3)


def main():
    records = fixture()
    index = Index(records)
    counters = [frequencies(record) for record in records]
    print(json.dumps({
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "platform_version": platform.mac_ver()[0] or platform.release(),
        "arch": platform.machine(),
        "bookmarks": len(records),
        "terms": len(index.postings),
        "repeats": 7,
        "lookups_per_repeat": 12,
        "index_build_ms": millis(lambda: Index(records), 1),
        "scan_preparation_ms": millis(lambda: [frequencies(record) for record in records], 1),
    }))
    for terms, mode in [
        (("rare", "topic17"), "or"),
        (("rare", "reference"), "and"),
        (("reference", "collection"), "or"),
        (("rare", "unknown"), "and"),
    ]:
        indexed = lambda: index.search(terms, mode)
        linear = lambda: scan(index, counters, terms, mode)
        expected = linear()
        assert indexed() == expected
        print(json.dumps({
            "mode": mode, "terms": terms, "results": len(expected[0]),
            "index_ms": millis(indexed, 12), "scan_ms": millis(linear, 12),
        }))


if __name__ == "__main__":
    main()
