"""Report comparison rules for FA23-BCS-045."""
import re

STOP_WORDS = set("the a of to and in for with on by is are".split())
LIMIT = 250


def fingerprints(text):
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP_WORDS]
    return set(zip(words, words[2:]))


def score(a, b):
    larger = max(len(a), len(b))
    return 1000 * len(a & b) // larger if larger else 0


def pair_offset(n, row):
    """Number of pairs before row i in the triangle of pairs i < j."""
    return row * (2 * n - row - 1) // 2


def compare(prints, first, last):
    """Compare rows [first, last) with all later reports."""
    n = len(prints)
    return compare_pairs(prints, pair_offset(n, first), pair_offset(n, last))


def compare_pairs(prints, start, stop):
    """Compare a slice of the triangle, possibly cutting through a row."""
    n = len(prints)
    top = []
    compared = flagged = 0
    for i, a in enumerate(prints):
        offset = pair_offset(n, i)
        if offset >= stop:
            break
        if offset + n - i - 1 <= start:
            continue
        left = i + 1 + max(0, start - offset)
        right = min(n, i + 1 + stop - offset)
        for j in range(left, right):
            value = score(a, prints[j])
            compared += 1
            flagged += value >= LIMIT
            # Visit pairs in ascending order, retaining earlier pairs on ties.
            if len(top) < 5 or value > top[-1][2]:
                top.append([i, j, value])
                top.sort(key=lambda pair: -pair[2])
                del top[5:]
    return {"compared": compared, "flagged": flagged, "top": top}
