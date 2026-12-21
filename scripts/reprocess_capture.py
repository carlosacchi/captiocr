"""Reprocess a RAW capture using its recorded options, without overwriting files."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from captiocr.core.transcript import reprocess  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output_name", nargs="?")
    args = parser.parse_args()
    try:
        output = reprocess(args.raw, args.output_name)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not output:
        parser.error("No timestamped captions found.")
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
