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
from .caption_layout import CaptionLayout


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
    _SPEAKER = re.compile(r"(?<!\S)\[[^\[\]\n]+ [^\[\]\n]+\](?= |$)")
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
        for pattern in (cls._LABEL, cls._SPEAKER):
            for label in pattern.finditer(frame):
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

    @classmethod
    def _extension(cls, old_line, previous, current, minimum):
        """Locate a live, unfinished sentence repeated at the start of a longer reading."""
        old = old_line.split()
        if not old or old[-1].endswith((".", "!", "?", ":", ";")):
            return None
        # Both readings must show the same open text. Never trim a changed word,
        # a speaker, a numerical sign or a qualifying prefix from the earlier line.
        start = len(old)
        while start and not old[start - 1].endswith((".", "!", "?", ":", ";")):
            start -= 1
        tail = old[start:]
        if len(tail) < max(5, minimum) or len(tail) >= len(current):
            return None
        key = [cls._key(w) for w in tail]
        if key != [cls._key(w) for w in previous[-len(tail):]]:
            return None
        if key != [cls._key(w) for w in current[:len(tail)]]:
            return None
        return " ".join(old[:start] + current)

    def filter_duplicate_blocks_aggressive(
        self, text_blocks: list[tuple[str, str]],
        emit_score_threshold: float = POST_PROCESS_EMIT_SCORE_THRESHOLD,
        freq_window_size: int = POST_PROCESS_FREQ_WINDOW_SIZE,
        frame_window: int = POST_PROCESS_FRAME_CONSENSUS_WINDOW,
        min_sentence_words: int = POST_PROCESS_MIN_SENTENCE_WORDS,
        caption_mode: bool = True,
        **legacy,
    ) -> list[tuple[str, str]]:
        """Join rolling captions and preserve incompatible readings at their timestamps.

        Frequency and recent votes only control rejection of isolated border
        noise. No lexical token needs a minimum score or sentence length.
        """
        stats = dict.fromkeys((
            "speaker_names_repaired", "dropped_ui_artifact", "dropped_ocr_artifact",
            "dropped_empty_novel", "dropped_low_score", "merges_performed",
            "possible_drops_detected", "revisions", "short_segments", "progressive_extensions",
        ), 0)
        stats["total_frames"] = len(text_blocks)
        layout = CaptionLayout(text_blocks) if caption_mode else None
        stats["speaker_labels"] = len(layout.speakers) if layout else 0
        stats["suspect_edges"] = 0
        result = []
        tail_index = None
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
                tail_index = None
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
                tail_index = None
            last_time = now
            if layout:
                text = layout.annotate(text, stats)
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
            if (tail_index is not None and previous and len(words) >= len(previous)
                    and previous[:-1] == words[:len(previous) - 1]):
                completed = words[len(previous) - 1]
                start, prefix = result[tail_index]
                if completed == previous[-1] + "." and prefix.split()[-1] == previous[-1]:
                    result[tail_index] = (start, prefix + ".")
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
                # Keep the new timestamp for each speaker following an extended turn.
                turns = list(self._turns(suffix, layout.speakers)) if layout and layout.speakers else [suffix]
                if tail_index is not None and right == len(words):
                    start, prefix = result[tail_index]
                    can_join = (continues and left > 0 and previous and prefix.split()[-1] == previous[-1]
                                and not words[left - 1].endswith((".", "!", "?")) and not turns[0].startswith("["))
                    if can_join:
                        result[tail_index] = (start, f"{prefix} {turns.pop(0)}")
                    else:
                        extended = self._extension(prefix, previous, turns[0].split(), min_sentence_words)
                        if extended is not None:
                            result[tail_index] = (start, extended)
                            stats["progressive_extensions"] += 1
                            turns.pop(0)
                for turn in turns:
                    result.append((timestamp, turn))
                    if right == len(words):
                        tail_index = len(result) - 1
            previous = words

        stats["chunks_emitted"] = len(result)
        self._last_post_process_stats = stats
        self.logger.info("Transcript diagnostics %s", stats)
        return result

    @classmethod
    def _turns(cls, text, speakers):
        start = 0
        for match in cls._SPEAKER.finditer(text):
            if match.start() and match.group()[1:-1] in speakers:
                yield text[start:match.start()].rstrip()
                start = match.start()
        yield text[start:]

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