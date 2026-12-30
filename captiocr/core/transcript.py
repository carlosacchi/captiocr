"""Shared UTF-8 capture reader and non-destructive transcript writer."""
import json
import re
from datetime import datetime
from itertools import count
from pathlib import Path

from ..config.constants import APP_VERSION
from ..models.capture_config import CaptureConfig
from .text_processor import TextProcessor

ALGORITHM = "progressive-overlap-3"
STAMP = re.compile(r"^\[(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d\]")
EVENT = "# CaptiOCR "
OPTIONS = ("emit_score_threshold", "freq_window_size", "frame_window", "min_sentence_words")


def options(config):
    return {name: getattr(config, "post_process_" + name) for name in OPTIONS}


def parse_capture(path):
    metadata = {}
    blocks = []
    with Path(path).open(encoding="utf-8-sig") as source:
        for line in source:
            line = line.strip()
            if not line:
                continue
            if line == "CaptiOCR Processed Transcription" and not blocks:
                raise ValueError("Select the original RAW file instead of a processed transcript.")
            match = STAMP.match(line)
            if match:
                blocks.append((match.group(), line[match.end():].strip()))
            elif line.startswith(EVENT) and "Algorithm" in metadata:
                continue
            elif not blocks:
                key, _, value = line.partition(":")
                metadata[key] = value.strip()
            else:
                stamp, text = blocks[-1]
                blocks[-1] = (stamp, (text + " " + line).strip())
    return metadata, blocks


def recorded_config(metadata):
    config = CaptureConfig()
    if "Processing settings" in metadata:
        saved = json.loads(metadata["Processing settings"])
        if not isinstance(saved, dict):
            raise ValueError("Invalid processing settings.")
        config.from_dict({"post_process_" + key: saved[key] for key in OPTIONS if key in saved})
    return config


def create_unique(path):
    """Use exclusive creation even when another process writes in the same folder."""
    for index in count():
        if not index:
            candidate = path
        elif path.stem.endswith("_processed"):
            candidate = path.with_name(f"{path.stem[:-10]}_{index}_processed.txt")
        else:
            candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        try:
            return candidate.open("x", encoding="utf-8")
        except FileExistsError:
            continue


def reprocess(path, name=None, config=None):
    """Use recorded options by default, or an explicit profile for a new comparison."""
    path = Path(path)
    metadata, blocks = parse_capture(path)
    if not any(text for _, text in blocks):
        return None
    settings = options(config or recorded_config(metadata))
    processor = TextProcessor()
    processed = processor.filter_duplicate_blocks_aggressive(
        blocks, caption_mode=metadata.get("Caption mode", "").lower() == "true", **settings
    )
    if name and (Path(name).name != name or name in (".", "..") or re.search(r'[<>:"/\\|?*]', name)):
        raise ValueError("Choose a filename without a directory or special characters.")
    output = path.with_name(f"{name or path.stem}_processed.txt")
    with create_unique(output) as target:
        target.write("CaptiOCR Processed Transcription\n")
        target.write(f"Version: {APP_VERSION}\n")
        target.write(f"Processed: {datetime.now().isoformat(timespec='seconds')}\n")
        for key in ("Caption capture started", "Language", "Caption mode", "Tesseract"):
            if key in metadata:
                target.write(f"{key}: {metadata[key]}\n")
        target.write(f"Source version: {metadata.get('Version', 'unknown')}\n")
        target.write(f"Algorithm: {ALGORITHM}\n")
        target.write(f"Processing settings: {json.dumps(settings)}\n")
        target.write(f"Original blocks: {sum(bool(text) for _, text in blocks)}\n")
        target.write(f"Processed blocks: {len(processed)}\n\n--- Processing Diagnostics ---\n")
        for key, value in processor._last_post_process_stats.items():
            target.write(f"{key.replace('_', ' ').capitalize()}: {value}\n")
        target.write("\n" + "=" * 60 + "\n\n")
        for stamp, text in processed:
            target.write(f"{stamp} {text}\n")
        return Path(target.name)
