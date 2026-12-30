"""
Main entry point for CaptiOCR application.
"""
import ctypes
import logging
import sys
import tkinter as tk
from tkinter import messagebox

from captiocr.config.constants import APP_NAME, APP_VERSION

# Always use absolute imports for exe compatibility
from captiocr.ui.main_window import MainWindow
from captiocr.utils.file_manager import FileManager
from captiocr.utils.logger import LoggerSetup, get_logger


def set_dpi_awareness():
    """Set DPI awareness for accurate multi-monitor DPI detection."""
    if sys.platform != 'win32':
        return

    _log = logging.getLogger('CaptiOCR.DPI')

    try:
        DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        result = ctypes.windll.user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
        if result:
            _log.info("DPI awareness set to PER_MONITOR_AWARE_V2")
            return
    except (AttributeError, OSError, ctypes.ArgumentError) as e:
        _log.debug(f"SetProcessDpiAwarenessContext failed: {e}")

    try:
        PROCESS_PER_MONITOR_DPI_AWARE = 2
        result = ctypes.windll.shcore.SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE)
        if result == 0:  # S_OK
            _log.info("DPI awareness set to PROCESS_PER_MONITOR_DPI_AWARE")
            return
    except (AttributeError, OSError, ctypes.ArgumentError) as e:
        _log.debug(f"SetProcessDpiAwareness failed: {e}")

    try:
        result = ctypes.windll.user32.SetProcessDPIAware()
        if result:
            _log.info("DPI awareness set to basic DPI_AWARE")
            return
    except (AttributeError, OSError, ctypes.ArgumentError) as e:
        _log.debug(f"SetProcessDPIAware failed: {e}")

    _log.warning("Could not set DPI awareness - DPI detection may be inaccurate")


def main():
    """Main application entry point."""
    try:
        # Set DPI awareness before any GUI operations
        set_dpi_awareness()
        
        # Initialize logging (simplified for exe)
        try:
            LoggerSetup()
            logger = get_logger('CaptiOCR.Main')
            logger.info(f"Starting {APP_NAME} v{APP_VERSION}")
        except (OSError, ValueError) as log_error:
            # If logging fails, continue without it
            print(f"Warning: Logging initialization failed: {log_error}", file=sys.stderr)
            logger = None

        # Clean old log files (skip if fails)
        try:
            FileManager.clean_old_logs(keep_recent=20)
        except OSError as clean_error:
            if logger:
                logger.warning(f"Failed to clean old logs: {clean_error}")
            else:
                print(f"Warning: Failed to clean old logs: {clean_error}", file=sys.stderr)
        
        # Create and run main window
        app = MainWindow()
        app.run()
        
        if logger:
            logger.info(f"{APP_NAME} closed")
        
    except Exception as e:
        logging.getLogger(__name__).exception("Application startup failed")
        import traceback
        error_shown = False
        error_details = (
            f"Failed to start CaptiOCR:\n\n{e!s}\n\n"
            f"Error type: {type(e).__name__}"
        )

        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("CaptiOCR Error", error_details)
            root.destroy()
            error_shown = True
        except (tk.TclError, RuntimeError) as dialog_error:
            print(f"Error showing dialog: {dialog_error}", file=sys.stderr)

        # If dialog failed or succeeded, always create error file for debugging
        try:
            with open("captiocr_main_error.txt", "w", encoding="utf-8") as f:
                f.write(f"CaptiOCR Main Error: {e!s}\n")
                f.write(f"Type: {type(e).__name__}\n\n")
                f.write(f"Traceback:\n{traceback.format_exc()}\n")
            if not error_shown:
                print("Error details written to captiocr_main_error.txt", file=sys.stderr)
        except (OSError, UnicodeError) as file_error:
            print(f"CRITICAL: Could not write error file: {file_error}", file=sys.stderr)
            print(f"Original error: {error_details}", file=sys.stderr)


if __name__ == "__main__":
    main()