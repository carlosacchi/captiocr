"""
Screen capture functionality.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image, ImageGrab
except ImportError as e:
    logging.getLogger(__name__).error(f"Required package not found: {e}")
    raise

from ..config.constants import APP_VERSION, CAPTURES_DIR, TIMESTAMP_FORMAT
from ..models.capture_config import CaptureConfig
from ..utils.file_manager import FileManager
from .ocr import OCRProcessor
from .text_processor import TextProcessor
from .transcript import ALGORITHM, EVENT, create_unique, options, reprocess


class ScreenCapture:
    """Handle screen capture and OCR processing."""
    
    def __init__(self, ocr_processor: OCRProcessor, text_processor: TextProcessor,
                capture_config: CaptureConfig, monitor_manager=None):
        """
        Initialize screen capture.
        
        Args:
            ocr_processor: OCR processor instance
            text_processor: Text processor instance
            capture_config: Capture configuration
            monitor_manager: Optional monitor manager for multi-monitor support
        """
        self.ocr_processor = ocr_processor
        self.text_processor = text_processor
        self.capture_config = capture_config
        self.monitor_manager = monitor_manager
        self.logger = logging.getLogger('CaptiOCR.ScreenCapture')
        
        # Capture state
        self.capture_area: tuple[int, int, int, int] | None = None
        self.capture_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self._changed = threading.Condition()
        self._holds = set()
        self._generation = 0
        self._segment = 0
        self._active_since = None
        self._elapsed = 0.0
        self.confidence = None
        self.last_error = None
        self.file_manager = FileManager()
        self.current_capture_timestamp: str | None = None
        self.output_file_path: Path | None = None

        # Callbacks
        self.on_text_captured: Callable[[str], None] | None = None
        self.on_status_update: Callable[[str], None] | None = None
    
    def set_capture_area(self, area: tuple[int, int, int, int]) -> None:
        """
        Set the screen area to capture.
        
        Args:
            area: Tuple of (x1, y1, x2, y2) coordinates
        """
        with self._changed:
            self.confidence = None
            self._bounds = self.monitor_manager.get_virtual_screen_bounds() if self.monitor_manager else None
            if self.is_running and self.capture_area != area:
                try:
                    self._record_event("area", area)
                except OSError:
                    self.logger.error("Could not save area change")
                    self.last_error = "Cannot write to the RAW file."
                    self.request_stop()
            self.capture_area = area
            self._generation += 1
            self._changed.notify_all()

    def hold(self, reason: str, enabled: bool) -> None:
        """Invalidate outstanding OCR and wake the worker on the last resume."""
        with self._changed:
            if enabled == (reason in self._holds):
                return
            if enabled and not self._holds and self._active_since is not None:
                self._elapsed += time.monotonic() - self._active_since
                self._active_since = None
            if enabled:
                self._holds.add(reason)
                if reason == "pause":
                    self._segment += 1
            else:
                self._holds.discard(reason)
                if not self._holds:
                    self._active_since = time.monotonic()
            self._generation += 1
            self._changed.notify_all()

    @property
    def elapsed_seconds(self):
        with self._changed:
            active = 0 if self._active_since is None else time.monotonic() - self._active_since
            return int(self._elapsed + active)

    @property
    def is_running(self) -> bool:
        return bool(self.capture_thread and self.capture_thread.is_alive())

    def start_capture(self, language: str = "eng", caption_mode: bool = False) -> bool:
        """
        Start the capture process.
        
        Args:
            language: Language code for OCR
            caption_mode: Whether to use caption-optimized settings
            
        Returns:
            True if capture started successfully
        """
        if not self.capture_area:
            self.logger.error("No capture area set")
            return False
        
        if self.capture_thread and self.capture_thread.is_alive():
            self.logger.warning("Capture already in progress")
            return False
        
        # Reset state
        self.stop_event.clear()
        self.last_error = None
        self._holds.clear()

        # Create output file
        self.current_capture_timestamp = datetime.now().strftime(TIMESTAMP_FORMAT)
        filename = self.file_manager.create_capture_filename(self.current_capture_timestamp)
        self.output_file_path = CAPTURES_DIR / filename
        
        # Write header with full runtime parameters for audit/A/B comparison
        with create_unique(self.output_file_path) as f:
            self.output_file_path = Path(f.name)
            f.write(f"Caption capture started: {datetime.now()}\n")
            f.write(f"Language: {language}\n")
            f.write(f"Caption mode: {caption_mode}\n")
            f.write(f"Version: {APP_VERSION}\n")
            f.write("Comparison: exact after whitespace normalization\n")
            f.write(f"Min capture interval: {self.capture_config.min_capture_interval:.1f}s\n")
            f.write(f"Max capture interval: {self.capture_config.max_capture_interval:.1f}s\n")
            f.write(f"Visual polling: {self.capture_config.visual_polling}\n")
            f.write(f"Increase after: {self.capture_config.max_similar_captures}\n")
            f.write(f"Initial area: {self.capture_area}\n")
            f.write(f"Tesseract: {self.ocr_processor.get_tesseract_version() or 'unknown'}\n")
            f.write(f"Algorithm: {ALGORITHM}\n")
            f.write(f"Processing settings: {json.dumps(options(self.capture_config))}\n")
            f.write("Clean text mode: raw\n\n")

        self._active_since = time.monotonic()
        self._elapsed = 0.0
        self.confidence = None
        # Start capture thread
        self.capture_thread = threading.Thread(
            target=self._capture_loop,
            args=(language, caption_mode),
            daemon=True
        )
        self.capture_thread.start()
        
        self.logger.info(f"Capture started with language: {language}")
        return True
    
    def request_stop(self) -> None:
        with self._changed:
            if self._active_since is not None:
                self._elapsed += time.monotonic() - self._active_since
                self._active_since = None
            self.stop_event.set()
            self._changed.notify_all()

    def stop_capture(self) -> str | None:
        self.request_stop()
        if self.is_running:
            raise RuntimeError("Wait for capture to finish before saving")
        self.capture_thread = None
        return str(self.output_file_path) if self.output_file_path else None

    @staticmethod
    def ensure_screen_capture_permission() -> None:
        if sys.platform != "darwin":
            return
        import ctypes
        graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        graphics.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        graphics.CGPreflightScreenCaptureAccess.argtypes = []
        if not graphics.CGPreflightScreenCaptureAccess():
            graphics.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
            graphics.CGRequestScreenCaptureAccess.argtypes = []
            graphics.CGRequestScreenCaptureAccess()
            raise RuntimeError(
                "Screen Recording permission is required. Enable CaptiOCR (or your "
                "terminal when running from source) in System Settings > Privacy & "
                "Security > Screen & System Audio Recording, then restart the app."
            )

    def _grab_macos(self, area: tuple[int, int, int, int]) -> Image.Image:
        """Pass Tk points to screencapture without downsampling the Retina result."""
        x1, y1, x2, y2 = area
        if self.monitor_manager and not self.monitor_manager.validate_capture_area(area):
            raise RuntimeError("Keep the entire capture area on visible displays.")
        if x2 - x1 < 10 or y2 - y1 < 10:
            raise RuntimeError("The capture area is too small")
        fd, filepath = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            result = subprocess.run(
                ["/usr/sbin/screencapture", "-x", "-R", f"{x1},{y1},{x2-x1},{y2-y1}", filepath],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode:
                raise RuntimeError(
                    f"Screen capture failed ({result.returncode}): {result.stderr.strip()}. "
                    "Check Screen Recording permission and the selected display."
                )
            with Image.open(filepath) as image:
                return image.copy()
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Screen capture timed out after 5 seconds") from exc
        finally:
            os.unlink(filepath)

    def _grab(self, area):
        if sys.platform == "darwin":
            return self._grab_macos(area)
        # Pixel coordinates are already per-monitor DPI aware, including negative origins.
        try:
            return ImageGrab.grab(bbox=area, all_screens=True)
        except OSError:
            if not self._bounds:
                raise
            x, y, _, _ = self._bounds
            left, top, right, bottom = area
            return ImageGrab.grab(all_screens=True).crop((left - x, top - y, right - x, bottom - y))

    def _capture_loop(self, language: str, caption_mode: bool) -> None:
        """One writer per session. A hold or move invalidates outstanding screenshots."""
        generation = None
        area = self.capture_area
        segment = self._segment
        previous = ""
        counts = {"screenshots": 0, "ocr": 0, "written": 0, "stale": 0, "skipped_static": 0, "errors": 0}
        boundary = False
        deadline = time.monotonic() + 0.5
        errors = 0
        config = self.capture_config
        try:
            while True:
                with self._changed:
                    while not self.stop_event.is_set():
                        if self._holds:
                            self._changed.wait()
                            continue
                        if generation != self._generation:
                            if generation is not None:
                                boundary = boundary or area != self.capture_area or segment != self._segment
                                deadline = 0
                            segment = self._segment
                            generation = self._generation
                            area = self.capture_area
                            if boundary:
                                previous = ""
                            last_pixels = None
                            force_at = 0
                            similar = 0
                            errors = 0
                            interval = config.reset_interval()
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        self._changed.wait(remaining)
                    if self.stop_event.is_set():
                        break

                started = time.monotonic()
                try:
                    image = self._grab(area)
                    counts["screenshots"] += 1
                    if generation != self._generation or self.stop_event.is_set():
                        continue
                    if config.visual_polling:
                        pixels = (image.size, image.mode, image.tobytes())
                        if started < force_at and pixels == last_pixels:
                            counts["skipped_static"] += 1
                            deadline = min(force_at, started + config.min_capture_interval)
                            deadline = max(time.monotonic() + 0.05, deadline)
                            continue
                    image = self.ocr_processor.optimize_image_for_ocr(image)
                    counts["ocr"] += 1
                    raw = self.ocr_processor.process_image(image, language, caption_mode)
                    text = self.text_processor.clean_text_raw(raw)
                    if config.visual_polling:
                        last_pixels = pixels
                        force_at = started + config.max_capture_interval
                    errors = 0
                except (RuntimeError, OSError) as exc:
                    counts["errors"] += 1
                    errors += 1
                    self.logger.warning("Frame failure %d (%s)", errors, type(exc).__name__)
                    if errors >= 3 and generation == self._generation:
                        raise RuntimeError("Screen capture or OCR failed three times") from exc
                    deadline = time.monotonic() + 1
                    continue

                written = False
                with self._changed:
                    if generation != self._generation or self.stop_event.is_set():
                        counts["stale"] += 1
                        continue
                    self.confidence = self.ocr_processor.last_confidence
                    if not text:
                        boundary = boundary or bool(previous)
                        previous = ""
                    elif not self.text_processor._is_ui_artifact(text) and text != previous:
                        stamp = datetime.now().strftime("[%H:%M:%S]")
                        with self.output_file_path.open("a", encoding="utf-8") as output:
                            if boundary:
                                output.write(f"{stamp}\n")
                            output.write(f"{stamp} {text}\n")
                        boundary = False
                        counts["written"] += 1
                        previous = text
                        written = True
                if written:
                    similar = 0
                    interval = config.reset_interval()
                    if self.on_text_captured:
                        self.on_text_captured(text)
                else:
                    similar += 1
                    if not config.visual_polling and similar >= config.max_similar_captures:
                        interval = config.increase_interval()
                deadline = max(time.monotonic() + 0.05, started + interval)
        except Exception as exc:
            self.last_error = "Capture stopped unexpectedly. Check the display, OCR engine and output folder."
            # Keep the worker traceback without logging OCR data from exception messages.
            failure = RuntimeError(type(exc).__name__).with_traceback(exc.__traceback__)
            self.logger.error("Capture stopped", exc_info=failure)
        finally:
            self.request_stop()
            counts["active_seconds"] = self.elapsed_seconds
            counts["not_written"] = counts["screenshots"] - counts["written"]
            try:
                self._record_event("summary", counts)
            except OSError:
                self.logger.error("Could not save final capture metrics")
                self.last_error = "Failed to write final diagnostics. Check the RAW file."

    def _record_event(self, kind, value):
        event = {"time": datetime.now().isoformat(timespec="seconds"), kind: value}
        with self.output_file_path.open("a", encoding="utf-8") as output:
            output.write(f"{EVENT}{json.dumps(event)}\n")

    def process_capture_file(self, filepath: str, custom_name: str | None = None) -> str | None:
        name = f"{custom_name}_{Path(filepath).stem}" if custom_name else None
        result = reprocess(filepath, name)
        return str(result) if result else None
