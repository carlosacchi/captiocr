"""Conservative layout hints for rolling captions with Teams-style speaker headings."""
from __future__ import annotations

import re
from collections import defaultdict

# A heading must recur before different utterances. Capitalized words alone are
# insufficient evidence, especially when a frame is repeated many times.
_NAME_PART = re.compile(r"[^\W\d_][^\W_]+(?:[-'\u2019][^\W_]+)*")
_EDGE = re.compile(r"^(?:[A-Z][a-z]{1,3} )?(?:[A-Z]{1,6} ){4,}(?=[a-z])", re.ASCII)


def _candidates(text):
    words = text.split()
    for start, first in enumerate(words):
        if start and not words[start - 1].endswith((".", "!", "?")):
            continue
        parts = []
        for end in range(start, min(start + 4, len(words) - 1)):
            part = first.lstrip("\u2018") if start == end else words[end]
            if not part.istitle() or not _NAME_PART.fullmatch(part):
                break
            parts.append(part)
            next_word = words[end + 1]
            if len(parts) >= 2 and next_word[0].isupper():
                yield " ".join(parts), next_word.casefold().rstrip(".,!?")


def find_speakers(blocks) -> set[str]:
    """Require repeated evidence for at least two labels seen together."""
    starts = defaultdict(set)
    frames = defaultdict(set)
    for index, (_, text) in enumerate(blocks):
        for label, word in _candidates(text):
            starts[label].add(word)
            frames[label].add(index)
    labels = {name for name in starts if len(starts[name]) >= 3 and len(frames[name]) >= 3}
    return {
        label for label in labels
        if any(other != label and frames[label] & frames[other]
               and not (other.startswith(label + " ") or label.startswith(other + " ")) for other in labels)
    }


class CaptionLayout:
    def __init__(self, blocks):
        self.speakers = find_speakers(blocks)
        names = "|".join(re.escape(name) for name in sorted(self.speakers, key=len, reverse=True))
        anchor = r"(?:^|(?<=[.!?] )|(?<=, )(?=\u2018))\u2018?"
        self.heading = re.compile(anchor + "(" + names + r")(?= )") if names else None

    def annotate(self, text: str, stats: dict) -> str:
        if self.heading:
            text = self.heading.sub(r"[\1]", text)
            # Only discard a run of isolated border marks immediately after a label.
            text, removed = re.subn(r"(?<=\] )~{3,} (?=\S)", "", text)
            stats["dropped_ocr_artifact"] += removed
        # A clipped top row can look like several uppercase tokens. Retain the
        # exact reading for review, including acronyms, signs and negations.
        if _EDGE.match(text):
            stats["suspect_edges"] += 1
            text = "[?] " + text
        return text
