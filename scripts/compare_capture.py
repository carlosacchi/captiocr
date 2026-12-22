"""Compare local transcripts to the same RAW file without printing captions or writing files."""
from __future__ import annotations

import argparse
import re
from collections import defaultdict
from pathlib import Path

_LINE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\s+(.+)$")
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_NUMBER = re.compile(r"(?<!\w)[<>+=\u2264\u2265\u2212-]*\d+(?:[.,:/]\d+)*%?")
_NEGATIONS = {
    "no", "not", "never", "neither", "nor", "none", "nobody", "nothing", "without", "cannot", "non", "mai", "senza",
}


def read_rows(path):
    rows = []
    date_offset = 0
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            match = _LINE.match(line)
            if not match:
                continue
            h, m, s = map(int, match.groups()[:3])
            timestamp = date_offset + h * 3600 + m * 60 + s
            if rows and timestamp < rows[-1][0] - 43200:
                date_offset += 86400
                timestamp += 86400
            rows.append((timestamp, match[4]))
    if not rows:
        raise ValueError("No timestamped captions found.")
    return rows


def _grams(words, length):
    for i in range(len(words) - length + 1):
        yield tuple(words[i:i + length])


def measure(rows):
    """Count words in repeated eight-word runs, counting each word at most once."""
    previous = {}
    repeated = count = 0
    triples = defaultdict(list)
    vocabulary, numbers = set(), set()
    for stamp, text in rows:
        words = _WORD.findall(text.lower().replace("\u2019", "'"))
        count += len(words)
        numbers.update(_NUMBER.findall(text))
        vocabulary.update(words)
        covered = set()
        for index, phrase in enumerate(_grams(words, 8)):
            if phrase in previous and 0 <= stamp - previous[phrase] <= 30:
                covered.update(range(index, index + 8))
        previous.update((phrase, stamp) for phrase in _grams(words, 8))
        repeated += len(covered)
        for phrase in _grams(words, 3):
            triples[phrase].append(stamp)
    return {
        "words": count, "repeated": repeated, "vocabulary": vocabulary, "numbers": numbers,
        "negations": {g: ts for g, ts in triples.items() if any(w in _NEGATIONS or w.endswith("n't") for w in g)},
        "numeric": {g: ts for g, ts in triples.items() if any(w.isdigit() for w in g)},
    }


def compare(raw, rows):
    """Allow a short phrase to span output lines when timestamps remain close."""
    metrics = measure(rows)
    words = [(stamp, word) for stamp, line in rows for word in _WORD.findall(line.lower().replace("\u2019", "'"))]
    index = defaultdict(list)
    for group in _grams(words, 3):
        if group[-1][0] - group[0][0] <= 30:
            index[tuple(w for _, w in group)].append(group[0][0])
    result = {
        "words": metrics["words"],
        "repeat_percent": round(100 * metrics["repeated"] / max(1, metrics["words"]), 2),
        "missing_unique_words": len(raw["vocabulary"] - metrics["vocabulary"]),
        "missing_number_forms": len(raw["numbers"] - metrics["numbers"]),
    }
    for key in ("negations", "numeric"):
        checks = raw[key]
        result[key + "_distinct"] = len(checks)
        result[key + "_missing"] = sum(phrase not in index for phrase in checks)
        result[key + "_outside_30s"] = sum(
            not any(abs(t - stamp) <= 30 for t in index.get(phrase, ()))
            for phrase, times in checks.items() for stamp in times
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("processed", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        rows = read_rows(args.raw)
        raw = measure(rows)
        print("RAW", compare(raw, rows))
        for number, path in enumerate(args.processed, 1):
            print(f"Transcript {number}", compare(raw, read_rows(path)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
