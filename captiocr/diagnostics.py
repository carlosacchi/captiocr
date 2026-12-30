"""Opt-in synthetic OCR validation; never reads saved user captures."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time


CAPTIONS = (
    "The project meeting starts tomorrow morning.",
    "Please review the budget before Friday.",
    "We confirmed the delivery date with the team.",
)


def _words(text: str) -> list:
    return re.findall(r"[a-z]+", text.lower())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for synthetic images and transcripts")
    parser.add_argument("--screen", action="store_true", help="Capture only a synthetic test window on macOS")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    # Set before importing application modules so diagnostics cannot touch user data.
    os.environ["CAPTIOCR_USER_DATA"] = str(output / "app-data")
    report = {"passed": False, "screen": args.screen, "frames": []}
    root = None
    overlay = None
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageTk
        from .config.constants import APP_VERSION
        from .core.capture import ScreenCapture
        from .core.ocr import OCRProcessor
        from .core.text_processor import TextProcessor
        from .models.capture_config import CaptureConfig
        from .utils.monitor_manager import MonitorManager

        ocr = OCRProcessor()
        if not ocr.is_tesseract_available():
            raise RuntimeError("Tesseract is unavailable")
        text_processor = TextProcessor()
        capture = ScreenCapture(ocr, text_processor, CaptureConfig())
        report.update(version=APP_VERSION, tesseract=ocr.get_tesseract_version())
        if args.screen:
            if sys.platform != 'darwin':
                raise RuntimeError("--screen is supported only on macOS")
            capture.ensure_screen_capture_permission()
            import tkinter as tk
            root = tk.Tk()
            root.title("CaptiOCR synthetic validation - no personal content")
            root.geometry("900x200+100+150")
            root.attributes('-topmost', True)
            label = tk.Label(root, borderwidth=0, highlightthickness=0)
            label.pack(fill=tk.BOTH, expand=True)
            capture.monitor_manager = MonitorManager()
            from .ui.capture_window import CaptureWindow

        font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"
        raw_lines = [
            f"Version: {APP_VERSION}\n",
            "Language: eng\n",
            "Caption mode: True\n\n",
        ]
        for index, caption in enumerate(CAPTIONS):
            # A 2x fixture also crosses the old one-megapixel resize threshold.
            scale = 1 if args.screen else 2
            expected = Image.new("RGB", (900 * scale, (200 if args.screen else 300) * scale), "white")
            font = ImageFont.truetype(font_path, 28 * scale)
            ImageDraw.Draw(expected).text((20 * scale, 55 * scale), caption, fill="black", font=font)
            expected.save(output / f"{index}-expected.png")
            started = time.monotonic()
            if args.screen:
                photo = ImageTk.PhotoImage(expected)
                label.configure(image=photo)
                root.update()
                x, y = label.winfo_rootx(), label.winfo_rooty()
                # Stay well inside the known test window, excluding borders and desktop.
                area = (x + 8, y + 8, x + label.winfo_width() - 8, y + label.winfo_height() - 8)
                capture.set_capture_area(area)
                if overlay is None:
                    overlay = CaptureWindow(root, area, capture.monitor_manager, transparency=0)
                    overlay.show()
                root.update()
                time.sleep(0.3)
                image = capture._grab(area)
            else:
                image = expected
            image.save(output / f"{index}-acquired.png")
            optimized = ocr.optimize_image_for_ocr(image)
            optimized.save(output / f"{index}-ocr-input.png")
            raw = ocr.process_image(optimized, "eng", True)
            (output / f"{index}-raw.txt").write_text(raw, encoding="utf-8")
            frame_passed = _words(raw) == _words(caption) and optimized.size == image.size
            report["frames"].append({
                "expected": caption, "raw": raw, "size": image.size,
                "ocr_size": optimized.size, "seconds": round(time.monotonic() - started, 3),
                "passed": frame_passed,
            })
            raw_lines.append(f"[12:00:0{index}] {raw}\n")
        raw_path = output / "raw.txt"
        raw_path.write_text(''.join(raw_lines), encoding="utf-8")
        processed_path = capture.process_capture_file(str(raw_path), "synthetic")
        if not processed_path:
            raise RuntimeError("Synthetic transcript post-processing failed")
        processed = Path(processed_path).read_text(encoding="utf-8")
        (output / "processed.txt").write_text(processed, encoding="utf-8")
        body = processed.split("=" * 60, 1)[-1]
        expected_words = {word for caption in CAPTIONS for word in _words(caption)}
        missing = sorted(expected_words - set(_words(body)))
        report["missing_processed_words"] = missing
        report["passed"] = all(frame["passed"] for frame in report["frames"]) and not missing
    except Exception as e:
        import traceback
        report["error"] = str(e)
        report["traceback"] = traceback.format_exc()
    finally:
        if overlay is not None:
            overlay.destroy()
        if root is not None:
            root.destroy()
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
