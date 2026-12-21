"""
Text processing and analysis utilities.
"""
from __future__ import annotations

import difflib
import logging
import math
import re
from collections import Counter, deque

from ..config.constants import (
    POST_PROCESS_EMIT_SCORE_THRESHOLD,
    POST_PROCESS_FRAME_CONSENSUS_WINDOW,
    POST_PROCESS_FREQ_WINDOW_SIZE,
    POST_PROCESS_MIN_SENTENCE_WORDS,
    TEXT_SIMILARITY_THRESHOLD,
)


class TextProcessor:
    """Process and analyze OCR text results."""

    def __init__(self, similarity_threshold: float = TEXT_SIMILARITY_THRESHOLD,
                 incremental_threshold: float | None = None):
        """
        Initialize text processor.

        Args:
            similarity_threshold: Threshold for text similarity (0-1)
            incremental_threshold: Threshold for incremental detection (0-1), defaults to 0.7
        """
        self.similarity_threshold = similarity_threshold
        self.incremental_threshold = incremental_threshold if incremental_threshold is not None else 0.7
        self.logger = logging.getLogger('CaptiOCR.TextProcessor')
        
        self._last_post_process_stats = {}
        self._whitespace_pattern = re.compile(r'\s+')

    _OVERLAY = re.compile(
        r"Click and drag to select capture area\.\s+Press ESC(?: or right-click)? to cancel\."
        r"\s+Press Enter(?: or double-click)? to confirm selection\.", re.IGNORECASE
    )
    _LABEL = re.compile(
        r"(?<!\S)([A-ZÀ-Þ][\w'’-]*(?: [A-ZÀ-Þ][\w'’-]*){0,3})\s+@(?=\s|$)"
        r"|(?<!\S)([A-ZÀ-Þ][\w'’-]*, [A-ZÀ-Þ][\w'’-]* \([^()\n]{1,30}\))(?=\s|$)"
    )

    def clean_text_raw(self, text: str) -> str:
        """
        Minimal cleaning for raw capture files.

        Remove control characters and normalize whitespace without stripping symbols.

        Args:
            text: Raw OCR text

        Returns:
            Lightly cleaned text
        """
        if not text:
            return ""

        # Remove control characters (except newline/tab) and null bytes
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)

        # Normalize newlines to spaces (raw file is one line per capture)
        text = text.replace('\n', ' ').replace('\r', ' ')

        # Normalize whitespace
        text = self._whitespace_pattern.sub(' ', text)

        return text.strip()

    clean_text = clean_text_raw

    def _is_ui_artifact(self, text: str) -> bool:
        return bool(self._OVERLAY.fullmatch(text.strip()))

    def has_significant_new_content(self, new_text: str, previous_text: str,
                                    threshold: float | None = None) -> bool:
        """Even a single changed character can matter. Accept the legacy argument."""
        return bool(new_text.strip()) and new_text != previous_text

    # A missing qualifier is ambiguous even when the remaining words line up exactly.
    _QUALIFIERS = frozenset((
        "non", "no", "mai", "senza", "solo", "se", "meno", "più",
        "not", "never", "without", "only", "if", "less", "more", "cannot", "must", "may",
        "ne", "pas", "jamais", "sans", "seulement", "si", "moins", "plus",
        "ni", "nunca", "sin", "solo", "más", "menos",
        "nicht", "kein", "keine", "nie", "ohne", "nur", "wenn", "weniger", "mehr",
        "não", "nunca", "sem", "apenas", "se", "menos", "mais",
    ))

    @staticmethod
    def _key(word: str) -> str:
        # Normalize only sentence capitalization and terminal punctuation in
        # alphabetic tokens. Preserve signs, acronyms, questions and numeric punctuation.
        base = word.rstrip(".,")
        if not base.isalpha() or base.isupper() or base.casefold() in TextProcessor._QUALIFIERS:
            return word
        return base.lower() if base.istitle() else base

    @classmethod
    def _align(cls, previous, words, minimum):
        """Return ordered spans to emit, whether they continue a line, and revision count.

        Only discount aligned words. Re-emit a changed sentence with its context,
        even if the frame also contains a completely new suffix.
        """
        if not previous:
            return [(0, len(words))], False, 0
        if words == previous:
            return [], False, 0
        if words[:len(previous)] == previous:
            return [(len(previous), len(words))], True, 0

        old = [cls._key(w) for w in previous]
        new = [cls._key(w) for w in words]
        if old != new and Counter(old) == Counter(new):
            return [(0, len(words))], False, 1
        matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
        matches = matcher.get_matching_blocks()
        minimum = max(2, minimum)
        if max(n for _, _, n in matches) < minimum:
            return [(0, len(words))], False, 0

        spans = []
        revisions = 0
        # Treat complete utterances and explicit speaker labels as context boundaries.
        boundaries = {0, len(words)}
        for index, word in enumerate(words):
            if word.endswith((".", "!", "?", ";", ":")):
                boundaries.add(index + 1)
        frame = " ".join(words)
        for label in cls._LABEL.finditer(frame):
            boundaries.add(len(frame[:label.start()].split()))
        for tag, i, end, j, stop in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag == "delete" and not i:
                # A leading scroll is expected. Short qualifier deletions can invert a statement.
                removed = previous[:end]
                critical = any(
                    w.casefold().strip(".,!?") in cls._QUALIFIERS or re.search(r"\d|n['’]t\b", w, re.IGNORECASE)
                    for w in removed[-3:]
                )
                if not critical and len(words) > len(previous) - end:
                    continue
            if tag == "insert" and i == len(previous) and (not revisions or j in boundaries):
                spans.append((j, stop))
                continue

            # Never silently splice out an insertion, substitution or deletion.
            revisions += 1
            left = min(j, len(words) - 1)
            right = max(stop, left + 1)
            # For long captions, repeated clauses separated by commas can be
            # skipped only when that complete clause still matches word for word.
            while left not in boundaries:
                left -= 1
            while right not in boundaries:
                right += 1
            if right - left > 30:
                for pos in range(left + 1, right):
                    if not words[pos - 1].endswith(",") or words[pos - 1][:-1].isdigit():
                        continue
                    if pos + 6 <= j:
                        left = pos
                    if pos >= stop + 6:
                        right = pos
                        break
            spans.append((left, right))

        merged = []
        for left, right in spans:
            if merged and left <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
            else:
                merged.append((left, right))
        return merged, not revisions, revisions

    @staticmethod
    def _seconds(stamp: str) -> int:
        h, m, s = map(int, stamp.strip("[]").split(":"))
        return h * 3600 + m * 60 + s

    def filter_duplicate_blocks_aggressive(
        self, text_blocks: list[tuple[str, str]],
        emit_score_threshold: float = POST_PROCESS_EMIT_SCORE_THRESHOLD,
        freq_window_size: int = POST_PROCESS_FREQ_WINDOW_SIZE,
        frame_window: int = POST_PROCESS_FRAME_CONSENSUS_WINDOW,
        min_sentence_words: int = POST_PROCESS_MIN_SENTENCE_WORDS,
        **legacy,
    ) -> list[tuple[str, str]]:
        """Join rolling captions and preserve incompatible readings at their timestamps.

        Frequency and recent votes only control rejection of isolated border
        noise. No lexical token needs a minimum score or sentence length.
        """
        stats = dict.fromkeys((
            "speaker_names_repaired", "dropped_ui_artifact", "dropped_ocr_artifact",
            "dropped_empty_novel", "dropped_low_score", "merges_performed",
            "possible_drops_detected", "revisions", "short_segments",
        ), 0)
        stats["total_frames"] = len(text_blocks)
        result = []
        previous = []
        last_time = None
        recent = deque(maxlen=frame_window)
        window = deque()
        frequency = Counter()
        for timestamp, raw in text_blocks:
            text = self.clean_text_raw(raw)
            if not text:
                # A session boundary after a pause, blank interval or area change.
                previous = []
                last_time = None
                recent.clear()
                window.clear()
                frequency.clear()
                continue
            if self._is_ui_artifact(text):
                stats["dropped_ui_artifact"] += 1
                continue
            now = self._seconds(timestamp)
            if last_time is not None and (now - last_time) % 86400 > 30:
                stats["possible_drops_detected"] += 1
                previous = []
            last_time = now
            words = text.split()
            tokens = set(words)
            recent.append(tokens)
            window.append(tokens)
            frequency.update(tokens)
            if len(window) > freq_window_size:
                for word in window.popleft():
                    frequency[word] -= 1
                    if not frequency[word]:
                        del frequency[word]

            if re.fullmatch(r"[|_~\s]{3,}", text):
                score = sum(
                    (1 + math.log((len(window) + 1) / (frequency[w] + 1)))
                    * sum(w in frame for frame in recent) / len(recent)
                    for w in tokens
                )
                if score < emit_score_threshold:
                    stats["dropped_low_score"] += 1
                    continue

            spans, continues, revisions = self._align(previous, words, min_sentence_words)
            # Restore punctuation added to a completed caption before the next sentence begins.
            if (previous and result and len(words) >= len(previous)
                    and previous[:-1] == words[:len(previous) - 1] and result[-1][1].endswith(previous[-1])):
                completed = words[len(previous) - 1]
                if completed == previous[-1] + ".":
                    start, prefix = result[-1]
                    result[-1] = (start, prefix + ".")
            stats["revisions"] += revisions
            if not spans:
                stats["dropped_empty_novel"] += 1
            if sum(end - start for start, end in spans) < len(words) and spans:
                stats["merges_performed"] += 1
            for left, right in spans:
                if right - left < min_sentence_words:
                    stats["short_segments"] += 1
                suffix = " ".join(words[left:right])
                # Keep original spelling. Fuzzy name replacement can change attribution.
                suffix = self._LABEL.sub(lambda m: f"[{m.group(1) or m.group(2)}]", suffix)
                can_join = (continues and result and previous and result[-1][1].endswith(previous[-1])
                            and not words[left - 1].endswith((".", "!", "?")) and not suffix.startswith("["))
                if can_join:
                    start, prefix = result[-1]
                    result[-1] = (start, f"{prefix} {suffix}")
                else:
                    result.append((timestamp, suffix))
            previous = words

        stats["chunks_emitted"] = len(result)
        self._last_post_process_stats = stats
        self.logger.info("Transcript diagnostics %s", stats)
        return result

    def truncate_for_display(self, text: str, max_chars: int = 50, max_lines: int = 2) -> str:
        """
        Truncate text for UI display.
        
        Args:
            text: Text to truncate
            max_chars: Maximum number of characters
            max_lines: Maximum number of lines
            
        Returns:
            Truncated text with ellipsis if needed
        """
        if not text:
            return ""
        
        # Split into lines and limit
        lines = text.split('\n')
        if len(lines) > max_lines:
            text = '\n'.join(lines[:max_lines]) + "..."
        
        # Also limit total characters
        if len(text) > max_chars:
            text = text[:max_chars] + "..."
        
        return text