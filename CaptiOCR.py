#!/usr/bin/env python
"""
CaptiOCR - Main entry point
"""
import logging
import os
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout


def main():
    """Main entry point for CaptiOCR."""
    try:
        # Ensure the captiocr module can be found
        if hasattr(sys, '_MEIPASS'):
            # Running in PyInstaller bundle
            base_path = sys._MEIPASS
        else:
            # Running in development
            base_path = os.path.dirname(os.path.abspath(__file__))

        # Add base path to sys.path if not already there
        if base_path not in sys.path:
            sys.path.insert(0, base_path)

        # Import and run the main application
        from captiocr.main import main as app_main
        app_main()

    except Exception as e:
        logging.getLogger(__name__).exception("Failed to start CaptiOCR")
        error_message = f"Failed to start CaptiOCR:\n\n{e!s}"
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("CaptiOCR Error", error_message)
            root.destroy()
        except Exception as dialog_error:
            logging.getLogger(__name__).exception("Could not display the startup error")
            try:
                import traceback
                with open("captiocr_error.txt", "w", encoding="utf-8") as f:
                    f.write(f"CaptiOCR Error: {e!s}\n\n")
                    f.write(f"Traceback:\n{traceback.format_exc()}\n\n")
                    f.write(f"Dialog error: {dialog_error!s}\n")
                print(f"Error logged to captiocr_error.txt: {error_message}", file=sys.stderr)
            except (OSError, UnicodeError) as file_error:
                # Last resort - print to stderr
                print(f"CRITICAL ERROR: {error_message}", file=sys.stderr)
                print(f"Could not create error file: {file_error}", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--validate-synthetic"]:
        del sys.argv[1]
        from captiocr.diagnostics import main as validate_synthetic
        raise SystemExit(validate_synthetic())
    with ExitStack() as streams:
        if sys.platform == "win32" and not hasattr(sys, "_MEIPASS"):
            import ctypes

            # Detached console handles are invalid when launched with python.exe.
            if ctypes.windll.kernel32.FreeConsole():
                sink = streams.enter_context(open(os.devnull, "w", encoding="utf-8"))
                streams.enter_context(redirect_stdout(sink))
                streams.enter_context(redirect_stderr(sink))
        main()
