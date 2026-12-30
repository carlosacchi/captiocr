"""
Main application window.
"""
from __future__ import annotations

import re
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from queue import Empty, SimpleQueue
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from captiocr.config.app_info import app_info

from ..config.constants import (
    APP_NAME,
    APP_VERSION,
    CAPTURE_TRANSPARENCY_LEVELS,
    DEFAULT_CAPTURE_TRANSPARENCY,
    GITHUB_RELEASES_URL,
    MAIN_WINDOW_HEIGHT,
    MAIN_WINDOW_WIDTH,
    SUPPORTED_LANGUAGES,
)
from ..config.settings import Settings
from ..core.capture import ScreenCapture
from ..core.ocr import OCRProcessor
from ..core.text_processor import TextProcessor
from ..core.transcript import reprocess
from ..utils.file_manager import FileManager
from ..utils.language_manager import LanguageManager
from ..utils.logger import get_logger
from ..utils.monitor_manager import MonitorManager
from .capture_window import CaptureWindow
from .dialogs import (
    IntervalConfigDialog,
    LanguageDownloadDialog,
    PostProcessConfigDialog,
    SettingsDialog,
)
from .macos_widgets import Card, ClickForwarder, RoundedButton, SegmentedControl
from .selection_window import SelectionWindow
from .theme import (
    ACCENT,
    ACCENT_ACTIVE,
    CAPTION_INK,
    DANGER,
    DANGER_ACTIVE,
    INK,
    LINK,
    MUTED,
    START_LABEL,
    SURFACE,
    native,
    ui_font,
)

keyboard = None
if sys.platform == "win32":
    try:
        import keyboard
    except ImportError:
        pass


class MainWindow:
    """Main application window."""
    
    def __init__(self):
        """Initialize main window."""
        self.logger = get_logger('CaptiOCR.MainWindow')
        
        # Create root window
        self.root = tk.Tk()
        self.root.title(app_info.app_name)

        # The capture callback needs the UI queue before components are created.
        self._init_variables()
        self._init_components()
        self._set_window_icon()
        self._init_ui()
        self._load_settings()
        
        # Set window properties
        self._configure_window()
        
        # Bind close event
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        if sys.platform == "darwin":
            self.root.createcommand("tk::mac::Quit", self.on_closing)
            self.root.after(100, self._activate_macos)
            self._click_forwarder = ClickForwarder(self.root)
            try:
                self._click_forwarder.install()
            except ImportError as exc:
                self.logger.warning("Clicks need CaptiOCR to be the active application: %s", exc)
        
        self.logger.info("Main window initialized")

        self._hotkey = None
        if keyboard is not None:
            try:
                # The global shortcut runs on a worker thread.
                self._hotkey = keyboard.add_hotkey("ctrl+q", lambda: self.root.after(0, self._on_ctrl_q_toggle))
            except Exception:
                self.logger.exception("Could not register global Ctrl+Q")
        if self._hotkey is None:
            self.logger.warning("Ctrl+Q is available only while CaptiOCR has focus")
            self.root.bind_all("<Control-q>", self._on_ctrl_q_toggle)

        # Schedule Tesseract check on startup (before update check)
        self.root.after(500, self._check_tesseract_on_startup)

        # Schedule automatic update check after UI has rendered
        self.root.after(3000, self._check_for_updates_startup)

    def _check_tesseract_on_startup(self) -> None:
        """Check Tesseract availability at startup and offer options if missing."""
        if self.ocr_processor.is_tesseract_available():
            return

        self._show_tesseract_options_dialog()

    def _show_tesseract_options_dialog(self) -> None:
        """Show a dialog with three options when Tesseract is not found."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Tesseract OCR Not Found")
        dialog.resizable(False, False)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=20)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text="Tesseract OCR was not found on this machine.\n\n"
                 "CaptiOCR requires Tesseract to perform text recognition.\n\n"
                 "Choose an option:",
            justify=tk.LEFT,
            wraplength=360
        ).pack(anchor=tk.W, pady=(0, 12))

        def on_auto_install():
            dialog.destroy()
            self.status_var.set("Installing Tesseract OCR...")
            self.start_button.config(state=tk.DISABLED)

            def _install():
                success = self.ocr_processor.install_tesseract()
                self.root.after(0, lambda: self._on_tesseract_install_done(success))

            threading.Thread(target=_install, daemon=True).start()

        def on_browse():
            dialog.destroy()
            self._browse_for_tesseract()

        def on_skip():
            dialog.destroy()
            self._show_tesseract_manual_url_dialog(
                title="Tesseract OCR Required",
                message="Tesseract OCR is required to use CaptiOCR.\n"
                        "Please install it manually:"
            )

        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=tk.X, pady=(0, 4))

        if sys.platform == 'darwin':
            auto_install_label = "Install automatically (Homebrew)"
            browse_label = "Browse for tesseract..."
        else:
            auto_install_label = "Install automatically (winget)"
            browse_label = "Browse for tesseract.exe..."

        ttk.Button(
            btn_frame,
            text=auto_install_label,
            command=on_auto_install,
            width=32
        ).pack(fill=tk.X, pady=2)

        ttk.Button(
            btn_frame,
            text=browse_label,
            command=on_browse,
            width=32
        ).pack(fill=tk.X, pady=2)

        ttk.Button(
            btn_frame,
            text="Skip (show manual instructions)",
            command=on_skip,
            width=32
        ).pack(fill=tk.X, pady=2)

        dialog.transient(self.root)
        self.root.wait_window(dialog)

    def _browse_for_tesseract(self) -> None:
        """Let the user manually locate the tesseract executable and initialize from it."""
        if sys.platform == 'win32':
            dialog_options = {
                'title': "Locate tesseract.exe",
                'filetypes': [("Tesseract", "tesseract.exe"), ("Executables", "*.exe")],
            }
        else:
            dialog_options = {
                'title': "Locate tesseract",
                'initialdir': '/opt/homebrew/bin' if sys.platform == 'darwin' else '/usr/bin',
            }
        path = filedialog.askopenfilename(**dialog_options)
        if not path:
            self._show_tesseract_manual_url_dialog(
                title="Tesseract OCR Required",
                message="Tesseract OCR is required to use CaptiOCR.\n"
                        "Please install it manually:"
            )
            return

        success = self.ocr_processor.initialize_tesseract_with_hint(path)
        if success:
            self.status_var.set("Ready")
            messagebox.showinfo(
                "Tesseract OCR Ready",
                f"Tesseract OCR was found and configured successfully.\n\n"
                f"Path: {path}"
            )
        else:
            if sys.platform == 'darwin':
                hint = "Please try again or install Tesseract with: brew install tesseract"
            else:
                hint = "Please try again or install Tesseract from the UB Mannheim website."
            messagebox.showerror(
                "Invalid Tesseract",
                f"The selected file does not appear to be a working tesseract executable.\n\n"
                f"Path: {path}\n\n"
                f"{hint}"
            )
            self._show_tesseract_manual_url_dialog(
                title="Tesseract OCR Required",
                message="Please install Tesseract OCR manually:"
            )

    def _on_tesseract_install_done(self, success: bool) -> None:
        """Handle result of automatic Tesseract installation."""
        self.start_button.config(state=tk.NORMAL)
        if success:
            self.status_var.set("Ready")
            messagebox.showinfo(
                "Tesseract OCR Installed",
                "Tesseract OCR was installed successfully. CaptiOCR is ready to use."
            )
        else:
            self.status_var.set("Tesseract not available")
            self._show_tesseract_manual_url_dialog(
                title="Installation Failed",
                message="Tesseract OCR could not be installed automatically.\n\n"
                        "Please install it manually:"
            )

    def _show_tesseract_manual_url_dialog(self, title: str, message: str) -> None:
        """Show a dialog with a clickable Tesseract download URL."""
        if sys.platform == 'darwin':
            url = "https://tesseract-ocr.github.io/tessdoc/Installation.html"
            message += "\n\nWith Homebrew: brew install tesseract"
        else:
            url = "https://github.com/UB-Mannheim/tesseract/wiki"
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=20)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text=message, justify=tk.LEFT, wraplength=340).pack(anchor=tk.W)

        link = tk.Label(
            frame, text=url,
            fg=LINK, cursor=native("pointinghand", "hand2"),
            font=ui_font(9, "underline", family="Arial")
        )
        link.pack(anchor=tk.W, pady=(4, 12))
        link.bind("<Button-1>", lambda _e: webbrowser.open(url))

        ttk.Button(frame, text="OK", command=dialog.destroy).pack()
        dialog.transient(self.root)
        self.root.wait_window(dialog)

    def _check_for_updates_startup(self) -> None:
        """Run update check in background thread on startup (silent on failure)."""
        def _check():
            from ..utils.update_checker import check_for_update, UpdateCheckError
            try:
                result = check_for_update(APP_VERSION)
            except UpdateCheckError as e:
                self.logger.warning("Startup update check unavailable: %s", e)
                return
            if result:
                self.root.after(0, lambda: self._show_update_popup(*result))

        threading.Thread(target=_check, daemon=True).start()

    def _check_for_updates_manual(self) -> None:
        """Run update check from Help menu (shows feedback to user)."""
        def _check():
            from ..utils.update_checker import check_for_update, UpdateCheckError
            try:
                result = check_for_update(APP_VERSION)
            except UpdateCheckError as e:
                error = str(e)
                self.root.after(0, lambda: messagebox.showerror("Update Check Failed", error))
                return
            if result:
                self.root.after(0, lambda: self._show_update_popup(*result))
            else:
                self.root.after(0, lambda: messagebox.showinfo(
                    "Check for Updates",
                    f"No newer release is available for your platform ({APP_VERSION})."
                ))

        threading.Thread(target=_check, daemon=True).start()

    def _show_update_popup(self, latest_version: str, release_url: str) -> None:
        """Show update available popup with download link."""
        answer = messagebox.askyesno(
            "Update Available",
            f"A new version of CaptiOCR is available!\n\n"
            f"Current version: {APP_VERSION}\n"
            f"Latest version: {latest_version}\n\n"
            "Would you like to open the download page?"
        )
        if answer:
            webbrowser.open(release_url or GITHUB_RELEASES_URL)

    def _on_ctrl_q_toggle(self, event=None):
        self._toggle_capture()

    def _init_variables(self) -> None:
        """Initialize UI variables."""
        # UI variables
        self.selected_lang = tk.StringVar(value=SUPPORTED_LANGUAGES[0][0])
        self.status_var = tk.StringVar(value="Ready")
        self.interval_status_var = tk.StringVar(value="Interval: --")
        self.debug_enabled = tk.BooleanVar(value=False)
        self.transparency_var = tk.IntVar(value=DEFAULT_CAPTURE_TRANSPARENCY)
        self.reveal_on_hover = tk.BooleanVar(value=False)
        self.use_caption_mode = tk.BooleanVar(value=True)  # Internal: True = Caption Mode
        self.use_document_mode = tk.BooleanVar(value=False)  # UI: False = Caption Mode default
        
        # State variables
        self.is_capturing = False
        self._stopping = False
        self._poll_id = None
        self._resume_id = None
        self._paused = False
        self._shutting_down = False
        self._updates = SimpleQueue()
        self.capture_area: tuple | None = None
        self._last_scale_factor: float | None = None
    
    def _init_components(self) -> None:
        """Initialize application components."""
        # Settings
        self.settings = Settings()
        
        # Core components
        self.ocr_processor = OCRProcessor()
        self.text_processor = TextProcessor(
            self.settings.text_similarity_threshold,
            self.settings.capture_config.incremental_threshold
        )
        self.capture_config = self.settings.capture_config
        
        # Screen capture (will be updated with monitor manager after creation)
        self.screen_capture = ScreenCapture(
            self.ocr_processor,
            self.text_processor,
            self.capture_config
        )
        
        # Set callbacks
        self.screen_capture.on_text_captured = self._updates.put

        # Managers
        self.file_manager = FileManager()
        self.language_manager = LanguageManager()
        self.monitor_manager = MonitorManager()
        
        # Set monitor manager in screen capture
        self.screen_capture.monitor_manager = self.monitor_manager
        
        # Windows
        self.selection_window: SelectionWindow | None = None
        self.capture_window: CaptureWindow | None = None
    
    
    def _init_ui(self) -> None:
        """Initialize user interface."""
        self.root.configure(bg=SURFACE)
        self._create_menu()
        self.main_frame = tk.Frame(self.root, bg=SURFACE, padx=18, pady=14)
        self.main_frame.pack(fill=tk.BOTH, expand=True)
        if sys.platform == "darwin":
            self._create_macos_widgets()
        else:
            self._create_widgets()
        self._show_interval_range()

    def _create_menu(self) -> None:
        """Create application menu."""
        menubar = tk.Menu(self.root)
        macos = sys.platform == "darwin"
        if macos:
            # Tk merges this menu into the application menu, which already provides Quit.
            app_menu = tk.Menu(menubar, name="apple", tearoff=0)
            menubar.add_cascade(menu=app_menu)
            app_menu.add_command(label=f"About {APP_NAME}", command=self._show_about)
            app_menu.add_command(label="Check for Updates...", command=self._check_for_updates_manual)
        
        # File menu
        file_menu = self.file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Reprocess Capture...", command=self._reprocess)
        file_menu.add_command(label="Open Captures Folder", command=self._open_captures_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Save Settings", command=self._save_settings)
        file_menu.add_command(label="Load Settings", command=self._load_settings_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Open Log Folder", command=self._open_log_folder)
        if not macos:
            file_menu.add_separator()
            file_menu.add_command(label="Exit", command=self.on_closing)
        
        # Settings menu
        settings_menu = self.settings_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Settings", menu=settings_menu)
        settings_menu.add_checkbutton(
            label="Enable Debug Logging",
            variable=self.debug_enabled,
            command=self._toggle_debug
        )
        settings_menu.add_separator()
        transparency_menu = tk.Menu(settings_menu, tearoff=0)
        settings_menu.add_cascade(label="Capture transparency", menu=transparency_menu)
        for level in CAPTURE_TRANSPARENCY_LEVELS:
            label = f"{level}%"
            if level == 0:
                label += " (opaque)"
            elif level == DEFAULT_CAPTURE_TRANSPARENCY:
                label += " (default)"
            transparency_menu.add_radiobutton(
                label=label, variable=self.transparency_var, value=level, command=self._change_transparency
            )
        transparency_menu.add_separator()
        transparency_menu.add_checkbutton(
            label="Reveal toolbar on hover", variable=self.reveal_on_hover, command=self._change_transparency
        )
        settings_menu.add_command(
            label="Configure Capture Interval...",
            command=self._configure_interval
        )
        settings_menu.add_command(
            label="Configure Post-Processing...",
            command=self._configure_post_processing
        )

        # Help menu
        if macos:
            window_menu = tk.Menu(menubar, name="window", tearoff=0)
            menubar.add_cascade(label="Window", menu=window_menu)
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        if not macos:
            help_menu.add_command(label="Check for Updates...", command=self._check_for_updates_manual)
            help_menu.add_separator()
            help_menu.add_command(label="About", command=self._show_about)
        help_menu.add_command(label="Instructions", command=self._show_instructions)
        help_menu.add_command(label="Privacy & Security", command=self._show_privacy_security)
        # Aqua recognizes the application menu only if it exists when the menu bar is attached.
        self.root.config(menu=menubar)
    
    def _create_widgets(self):
        surface, ink, muted, accent = SURFACE, INK, MUTED, ACCENT
        panel = self.main_frame

        def row(top=0):
            frame = tk.Frame(panel, bg=surface)
            frame.pack(fill=tk.X, pady=(top, 0))
            return frame

        def label(parent, title, size=9, color=muted, weight="normal", **kwargs):
            return tk.Label(parent, text=title, bg=surface, fg=color, font=ui_font(size, weight),
                            anchor="w", **kwargs)

        heading = row()
        label(heading, APP_NAME, 17, ink, "bold").pack(side=tk.LEFT)
        label(heading, "", color=accent, textvariable=self.status_var, justify=tk.RIGHT,
              wraplength=155).pack(side=tk.RIGHT)
        fields = row(10)
        label(fields, "Language", 10, ink).pack(side=tk.LEFT)
        self.lang_combo = ttk.Combobox(fields, textvariable=self.selected_lang, state="readonly",
                                       values=[lang[0] for lang in SUPPORTED_LANGUAGES], width=17,
                                       font=ui_font(10))
        self.lang_combo.pack(side=tk.RIGHT, ipady=3)
        self.lang_combo.bind("<<ComboboxSelected>>", self._on_language_changed)
        modes = row(12)
        self.mode_buttons = []
        for title, document in (("Captions", False), ("Document", True)):
            button = tk.Radiobutton(
                modes, text=title, value=document, variable=self.use_document_mode,
                command=self._on_document_mode_toggle, indicatoron=False, relief=tk.FLAT,
                offrelief=tk.FLAT, fg=ink, bg="#e9edf4", activebackground="#dde9ff",
                selectcolor="#bfd6ff", font=ui_font(10), pady=5, cursor="hand2",
            )
            button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
            self.mode_buttons.append(button)

        self.actions = row(12)
        self.start_button = tk.Button(
            self.actions, text=START_LABEL, command=self._toggle_capture,
            bg=accent, activebackground=ACCENT_ACTIVE, fg="white", activeforeground="white",
            relief=tk.FLAT, font=ui_font(11, "bold"), pady=7, cursor="hand2"
        )
        self.start_button.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self.pause_button = ttk.Button(self.actions, text="Pause", width=7, command=self._toggle_pause)
        self.redraw_button = ttk.Button(self.actions, text="Redraw", width=7, command=self._redraw)
        self.locate_button = ttk.Button(self.actions, text="Locate", width=7, command=self._locate)
        preview = row(14)
        label(preview, "Live preview", 10, ink, "bold").pack(side=tk.LEFT)
        self.timer_label = label(preview, "", 9, accent)
        self.timer_label.pack(side=tk.RIGHT)
        self.quality_label = label(preview, "", 9, muted)
        self.quality_label.pack(side=tk.RIGHT, padx=8)
        footer = tk.Frame(panel, bg=surface)
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
        label(footer, "", textvariable=self.interval_status_var).pack(side=tk.LEFT)
        tk.Button(footer, text="Open captures", command=self._open_captures_folder, relief=tk.FLAT,
                  font=ui_font(9, "bold"), fg=accent, bg=surface, cursor="hand2").pack(side=tk.RIGHT)
        self.captured_text_display = tk.Label(
            panel, text="Your latest caption will appear here.", anchor="nw", justify=tk.LEFT,
            font=ui_font(10), fg=muted, bg="white", height=4, width=1, padx=10, pady=9,
            highlightthickness=1, highlightbackground="#d9e1ef"
        )
        self.captured_text_display.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        self.captured_text_display.bind(
            "<Configure>", lambda e: self.captured_text_display.configure(wraplength=max(50, e.width - 24))
        )

    def _create_macos_widgets(self):
        """Build the Aqua layout: a settings group, the main action and the live preview."""
        panel = self.main_frame

        def label(parent, title="", size=10, color=INK, *style, **kwargs):
            return tk.Label(parent, text=title, bg=getattr(parent, "fill", SURFACE), fg=color,
                            font=ui_font(size, *style), anchor="w", **kwargs)

        # Aqua paints the window color around the pop-up button, so the group uses it too.
        group = Card(panel, fill=SURFACE)
        group.pack(fill=tk.X)

        def setting(title, last=False):
            line = tk.Frame(group, bg=group.fill, height=40)
            line.fill = group.fill
            line.pack(fill=tk.X, padx=12, pady=(1, 1))
            line.pack_propagate(False)
            label(line, title).pack(side=tk.LEFT)
            if not last:
                tk.Frame(group, bg="systemSeparatorColor", height=1).pack(fill=tk.X, padx=12)
            return line

        language = setting("Language")
        self.lang_combo = ttk.OptionMenu(
            language, self.selected_lang, self.selected_lang.get(),
            *(lang[0] for lang in SUPPORTED_LANGUAGES), command=self._on_language_changed,
        )
        self.lang_combo.pack(side=tk.RIGHT)
        mode = SegmentedControl(setting("Mode"), (("Captions", False), ("Document", True)),
                                self.use_document_mode, self._on_document_mode_toggle)
        mode.pack(side=tk.RIGHT)
        self.mode_buttons = [mode]
        label(setting("Interval", last=True), color=MUTED, textvariable=self.interval_status_var).pack(side=tk.RIGHT)

        self.actions = tk.Frame(panel, bg=SURFACE)
        self.actions.pack(fill=tk.X, pady=(14, 0))
        self.start_button = RoundedButton(
            self.actions, text=START_LABEL, command=self._toggle_capture, bg=ACCENT,
            activebackground=ACCENT_ACTIVE, fg="white", font=ui_font(10, "bold"), pady=8, radius=8,
        )
        self.start_button.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self.pause_button = RoundedButton(self.actions, text="Pause", width=6, command=self._toggle_pause)
        self.redraw_button = RoundedButton(self.actions, text="Redraw", width=6, command=self._redraw)
        self.locate_button = RoundedButton(self.actions, text="Locate", width=6, command=self._locate)

        heading = tk.Frame(panel, bg=SURFACE)
        heading.pack(fill=tk.X, pady=(16, 6))
        label(heading, "Live Preview", 10, INK, "bold").pack(side=tk.LEFT)
        self.timer_label = label(heading, size=9, color=MUTED)
        self.timer_label.pack(side=tk.RIGHT)
        self.quality_label = label(heading, size=9, color=MUTED)
        self.quality_label.pack(side=tk.RIGHT, padx=8)

        footer = tk.Frame(panel, bg=SURFACE)
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(12, 0))
        ttk.Button(footer, text="Open Captures", command=self._open_captures_folder).pack(side=tk.RIGHT)
        label(footer, size=9, color=MUTED, textvariable=self.status_var, justify=tk.LEFT,
              wraplength=220).pack(side=tk.LEFT)

        preview = Card(panel, fill="systemTextBackgroundColor", height=120)
        preview.pack(fill=tk.BOTH, expand=True)
        self.captured_text_display = label(
            preview, "Your latest caption will appear here.", color=MUTED, justify=tk.LEFT, height=4, width=1
        )
        self.captured_text_display.configure(anchor="nw")
        self.captured_text_display.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)
        self.captured_text_display.bind(
            "<Configure>", lambda e: self.captured_text_display.configure(wraplength=max(50, e.width - 4))
        )

    def _show_interval_range(self):
        cfg = self.capture_config
        mode = "Visual" if cfg.visual_polling else "Auto"
        self.interval_status_var.set(f"{mode} · {cfg.min_capture_interval:g}–{cfg.max_capture_interval:g} s")

    def _session_controls(self, active):
        state = tk.DISABLED if active else tk.NORMAL
        self.lang_combo.config(state=tk.DISABLED if active else native(tk.NORMAL, "readonly"))
        for button in self.mode_buttons:
            button.config(state=state)
        self.file_menu.entryconfig("Load Settings", state=state)
        self.file_menu.entryconfig("Reprocess Capture...", state=state)
        for name in ("Configure Capture Interval...", "Configure Post-Processing..."):
            self.settings_menu.entryconfig(name, state=state)
        if active:
            self.pause_button.pack(side=tk.LEFT, padx=(0, 6), fill=tk.Y)
            self.redraw_button.pack(side=tk.LEFT, padx=(0, 6), fill=tk.Y)
            self.locate_button.pack(side=tk.LEFT, padx=(0, 6), fill=tk.Y)
            self.start_button.config(text="Stop", bg=DANGER, activebackground=DANGER_ACTIVE)
        else:
            self._paused = False
            self.pause_button.config(text="Pause")
            self.pause_button.pack_forget()
            self.timer_label.config(text="")
            self.quality_label.config(text="")
            self.redraw_button.pack_forget()
            self.locate_button.pack_forget()
            self.start_button.config(text=START_LABEL, bg=ACCENT, activebackground=ACCENT_ACTIVE, state=tk.NORMAL)
            self._show_interval_range()

    def _configure_window(self):
        self.root.update_idletasks()
        scale = max(1.0, self.root.winfo_fpixels("1i") / 96)
        width = max(round(MAIN_WINDOW_WIDTH * scale), self.root.winfo_reqwidth())
        height = max(round(MAIN_WINDOW_HEIGHT * scale), self.root.winfo_reqheight())
        width = min(width, self.root.winfo_screenwidth())
        height = min(height, self.root.winfo_screenheight() - 80)
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.minsize(width, height)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _activate_macos(self) -> None:
        try:
            from AppKit import NSApp, NSApplicationActivationPolicyRegular
            app = NSApp()
            if app is not None:
                app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
                app.activateIgnoringOtherApps_(True)
        except (ImportError, RuntimeError) as exc:
            self.logger.warning("AppKit activation unavailable: %s", exc)
        self.root.lift()
        self.root.focus_force()

    def _set_window_icon(self) -> None:
        """Give Tk both the large application icon and the small Windows title-bar icon."""
        icons = []
        filenames = ("icon.ico", "icon16.ico")
        if sys.platform == "darwin":
            filenames = ("icon.png",) if getattr(sys, "frozen", False) else ("captiocr_logo.png",)
        for filename in filenames:
            path = self.file_manager.get_resource_path(filename)
            try:
                with Image.open(path) as image:
                    icons.append(ImageTk.PhotoImage(image.convert("RGBA"), master=self.root))
            except (OSError, ValueError, tk.TclError) as exc:
                self.logger.warning("Cannot load %s: %s", filename, exc)

        if icons:
            try:
                self.root.iconphoto(True, *icons)
            except tk.TclError as exc:
                self.logger.warning("Cannot set the window icon: %s", exc)

    def _load_settings(self) -> None:
        """Load application settings."""
        if self.settings.load_last_config():
            self._apply_settings()

    def _apply_settings(self) -> None:
        """Sync the controls and capture worker after loading any profile."""
        self.capture_config = self.settings.capture_config
        self.screen_capture.capture_config = self.capture_config
        self.selected_lang.set(self.settings.language)
        self.debug_enabled.set(self.settings.debug_enabled)
        self.transparency_var.set(self.settings.capture_transparency)
        self.reveal_on_hover.set(self.settings.reveal_on_hover)
        self.use_caption_mode.set(self.settings.use_caption_mode)
        self.use_document_mode.set(not self.settings.use_caption_mode)
        self.text_processor.similarity_threshold = self.settings.text_similarity_threshold
        self.settings.apply_debug_mode()
        self._show_interval_range()

    def _toggle_capture(self):
        if self._stopping or self._shutting_down or (not self.is_capturing and self.root.grab_current()):
            return
        if self.is_capturing:
            self._stop_capture()
        elif not self.selection_window:
            self._start_capture()

    def _start_capture(self):
        if not self.ocr_processor.is_tesseract_available():
            messagebox.showerror("Tesseract Error", "Please install Tesseract first.")
            return
        self._select_area()

    def _toggle_pause(self):
        if self._stopping or not self.is_capturing or self.selection_window:
            return
        self._paused = not self._paused
        self.screen_capture.hold("pause", self._paused)
        action = "Resume" if self._paused else "Pause"
        self.pause_button.config(text=action)
        self.capture_window.pause_button.config(text=action)
        self.status_var.set("Paused" if self._paused else "Capturing")

    def _locate(self):
        if self.is_capturing and not self._stopping and not self.selection_window and self.capture_window:
            self.capture_window.locate()

    def _redraw(self):
        if self.is_capturing and not self._stopping and not self.selection_window:
            self.screen_capture.hold("selection", True)
            self.capture_window.hide()
            self._select_area()

    def _select_area(self):
        try:
            self.screen_capture.ensure_screen_capture_permission()
            if not self.monitor_manager.refresh_monitors():
                raise RuntimeError("Could not detect the current displays.")
            self.settings.update_monitor_config(self.monitor_manager)
            self.status_var.set("Select an area · Enter to confirm · Esc to cancel")
            self.selection_window = SelectionWindow(self.root, self.monitor_manager, self.settings)
            self.selection_window.on_selection_complete = self._on_selection_complete
            self.selection_window.on_selection_cancelled = self._on_selection_cancelled
            self.selection_window.show()
        except Exception as exc:
            self.logger.exception("Selection failed")
            if self.selection_window:
                self.selection_window.destroy()
            self._on_selection_cancelled()
            messagebox.showerror("Selection failed", str(exc))

    def _on_selection_complete(self, area, scale_factor=None):
        self.selection_window = None
        self._last_scale_factor = scale_factor
        if not self.monitor_manager.refresh_monitors() or not self.monitor_manager.validate_capture_area(area):
            self._on_selection_cancelled()
            messagebox.showwarning("Display changed", "Select an area on the current displays.")
            return
        if self.is_capturing:
            self.capture_window.capture_area = area
            self._on_capture_window_moved(area)
            self._restore_overlay()
            return
        self.capture_area = area
        self._begin_capture()

    def _on_selection_cancelled(self):
        self.selection_window = None
        if self.is_capturing:
            self._restore_overlay()
        else:
            self.status_var.set("Selection cancelled")

    def _restore_overlay(self):
        if not self.monitor_manager.validate_capture_area(self.capture_area):
            self.screen_capture.last_error = "The original area is no longer on a connected display."
            self._stop_capture()
            return
        try:
            self.capture_window.show()
        except tk.TclError:
            self.logger.exception("Cannot restore the capture controls")
            self.screen_capture.last_error = "Could not restore the capture controls."
            self._stop_capture()
            return
        self.status_var.set("Paused" if self._paused else "Capturing")
        # Give the compositor time to remove the selection surface.
        if self._resume_id is not None:
            self.root.after_cancel(self._resume_id)
        self._resume_id = self.root.after(150, self._resume_selection)

    def _resume_selection(self):
        self._resume_id = None
        if self.is_capturing and not self.selection_window and not self._stopping:
            self.screen_capture.hold("selection", False)

    def _begin_capture(self):
        try:
            lang_code = self._get_language_code() or "eng"
            self.capture_window = CaptureWindow(
                self.root, self.capture_area, self.monitor_manager, transparency=self.settings.capture_transparency
            )
            self.capture_window.reveal_on_hover = self.settings.reveal_on_hover
            self.capture_window.on_stop = self._stop_capture
            self.capture_window.on_redraw = self._redraw
            self.capture_window.on_pause = self._toggle_pause
            self.capture_window.on_position_changed = self._on_capture_window_moved
            self.capture_window.on_drag = lambda moving: self.screen_capture.hold("drag", moving)
            self.capture_window.show()
            self.screen_capture.set_capture_area(self.capture_area)
            if not self.screen_capture.start_capture(lang_code, self.use_caption_mode.get()):
                raise RuntimeError("Could not start capture.")
            self.is_capturing = True
            self.status_var.set("Capturing")
            self._session_controls(True)
            self._display_retry = False
            self._monitor_check = time.monotonic()
            self._poll_id = self.root.after(100, self._poll_capture)
        except Exception as exc:
            self.logger.exception("Could not begin capture")
            if self.screen_capture.is_running:
                self.is_capturing = True
                self._stop_capture()
            else:
                self._cleanup_capture()
            messagebox.showerror("Capture failed", str(exc))

    def _check_displays(self):
        previous = self.monitor_manager.monitors
        if not self.monitor_manager.refresh_monitors():
            # A docking transition can temporarily leave the desktop unavailable.
            self._display_retry = True
            self.screen_capture.hold("display", True)
            self.status_var.set("Checking displays...")
            return
        if not self.monitor_manager.validate_capture_area(self.capture_area):
            self._redraw()
        elif self.monitor_manager.monitors != previous:
            # A valid rectangle can still have a new virtual desktop origin.
            self.screen_capture.set_capture_area(self.capture_area)
            self.capture_window.refresh_position()
        if self._display_retry:
            self._display_retry = False
            self.screen_capture.hold("display", False)
            if not self.selection_window:
                self.status_var.set("Paused" if self._paused else "Capturing")

    def _poll_capture(self):
        self._poll_id = None
        if not self.is_capturing or self._stopping:
            return
        if not self.screen_capture.is_running:
            self._stop_capture()
            return
        check_interval = 1 if self._display_retry else 5
        if not self.selection_window and time.monotonic() - self._monitor_check >= check_interval:
            self._monitor_check = time.monotonic()
            self._check_displays()
            if not self.is_capturing or self._stopping:
                return
        try:
            while True:
                self._update_captured_text(self._updates.get_nowait())
        except Empty:
            pass
        seconds = self.screen_capture.elapsed_seconds
        timer = f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        self.timer_label.config(text=timer)
        self.capture_window.handle.config(text="Paused" if self._paused else timer)
        confidence = self.screen_capture.confidence
        self.quality_label.config(text="OCR —" if confidence is None else f"OCR {confidence:.0f}/100")
        if self.capture_config.visual_polling:
            self._show_interval_range()
        else:
            self.interval_status_var.set(native("{:.1f} s", "Interval: {:.1f}s").format(self.capture_config.current_interval))
        self._poll_id = self.root.after(100, self._poll_capture)

    def _stop_capture(self):
        if self._stopping or not self.is_capturing:
            return
        self._stopping = True
        self.screen_capture.request_stop()
        for timer in (self._poll_id, self._resume_id):
            if timer is not None:
                self.root.after_cancel(timer)
        self._poll_id = self._resume_id = None
        if self.selection_window:
            self.selection_window.destroy()
            self.selection_window = None
        if self.capture_window:
            self.capture_window.hide()
        self.start_button.config(state=tk.DISABLED, text="Stopping...")
        self._finish_stop()

    def _finish_stop(self):
        if self.screen_capture.is_running:
            self.root.after(100, self._finish_stop)
            return
        try:
            path = self.screen_capture.stop_capture()
            if path:
                self._process_capture_file(path)
            if self.screen_capture.last_error:
                self.status_var.set(self.screen_capture.last_error)
                if not self._shutting_down:
                    messagebox.showerror("Capture stopped", self.screen_capture.last_error)
        finally:
            self._cleanup_capture()
            if self._shutting_down:
                self.on_closing()

    def _reprocess(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Select a RAW capture", initialdir=self.file_manager.CAPTURES_DIR,
            filetypes=[("Text captures", "*.txt")],
        )
        if not path:
            return
        current = messagebox.askyesnocancel(
            "Reprocess Capture", "Use your current settings?\n\n"
            "Choose No to reuse the recorded settings or defaults for older files. "
            "A new file will be saved next to the original.", parent=self.root,
        )
        if current is None:
            return
        try:
            output = reprocess(path, config=self.capture_config if current else None)
            if output:
                messagebox.showinfo("Capture processed", f"Saved {output}", parent=self.root)
            else:
                messagebox.showwarning("No text", "No timestamped captions found.")
        except (ValueError, OSError) as exc:
            self.logger.error("Reprocessing failed (%s)", type(exc).__name__)
            messagebox.showerror("Could not process capture", str(exc))

    def _process_capture_file(self, filepath: str) -> None:
        """Process the captured file."""
        try:
            # Skip Save As dialog during shutdown to avoid blocking
            if getattr(self, '_shutting_down', False):
                self.logger.info("Shutdown in progress, processing file without prompt")
                custom_name = None
            else:
                # Ask for custom name
                custom_name = simpledialog.askstring(
                    "Save As",
                    "Enter a name for the captured file:",
                    parent=self.root
                )

                # If user cancelled, don't process the file
                if custom_name is None:
                    self.status_var.set("RAW saved")
                    return
            
            if custom_name:
                # Sanitize filename
                custom_name = re.sub(r'[^\w\-]', '_', custom_name)
            
            # Process the file
            processed_file = self.screen_capture.process_capture_file(filepath, custom_name)
            
            self.status_var.set("Transcript saved" if processed_file else "No captions found")

        except (OSError, ValueError, tk.TclError) as e:
            self.logger.error("Processing failed (%s)", type(e).__name__)
            self.status_var.set("Capture saved (processing failed)")
    
    def _cleanup_capture(self) -> None:
        """Clean up after capture."""
        if self.capture_window:
            self.capture_window.destroy()
            self.capture_window = None
        self._stopping = False
        self.is_capturing = False
        self.capture_area = None
        while not self._updates.empty():
            self._updates.get_nowait()
        self._session_controls(False)
        self.captured_text_display.config(text="Your latest caption will appear here.", foreground=MUTED)

    def _on_capture_window_moved(self, new_area: tuple) -> None:
        """Handle capture window movement."""
        self.capture_area = new_area
        self.screen_capture.set_capture_area(new_area)
    
    def _update_captured_text(self, text: str) -> None:
        """Update captured text display."""
        display_text = text if len(text) <= 135 else "…" + text[-134:]
        self.captured_text_display.config(
            text=display_text,
            foreground=CAPTION_INK
        )
    
    def _on_document_mode_toggle(self) -> None:
        """Handle document mode toggle - invert logic for caption mode."""
        # Inverted logic: Document Mode checked = Caption Mode OFF
        self.use_caption_mode.set(not self.use_document_mode.get())
        self.settings.use_caption_mode = self.use_caption_mode.get()
        
        mode = "Document Mode" if self.use_document_mode.get() else "Caption Mode"
        self.logger.info(f"OCR mode changed to: {mode}")
    
    def _get_language_code(self) -> str | None:
        """Get the selected language code."""
        selected = self.selected_lang.get()
        
        for lang_name, lang_code in SUPPORTED_LANGUAGES:
            if lang_name == selected:
                # Check if language is available
                if self.ocr_processor.check_language_available(lang_code):
                    return lang_code
                
                # Language not available, ask to download
                if messagebox.askyesno(
                    "Missing Language",
                    f"Language '{selected}' is not available.\n"
                    "Would you like to download it?"
                ):
                    if self._download_language(lang_code):
                        return lang_code
                    else:
                        # Download failed, return None to reset dropdown
                        messagebox.showinfo(
                            "Language Not Available",
                            f"Failed to download '{selected}'. Using English instead."
                        )
                        return None
                else:
                    # User cancelled download, return None to reset dropdown
                    messagebox.showinfo(
                        "Language Not Available",
                        f"'{selected}' is not available. Using English instead."
                    )
                    return None
        
        # Default to English
        return "eng"
    
    def _download_language(self, lang_code: str) -> bool:
        """Download a language file."""
        dialog = LanguageDownloadDialog(self.root, self.language_manager)
        return dialog.download_language(lang_code)
    
    def _on_language_changed(self, event=None) -> None:
        """Handle language selection change."""
        selected = self.selected_lang.get()
        lang_code = self._get_language_code()
        
        if lang_code:
            self.settings.language = selected
        else:
            # If no language code returned (download cancelled/failed), revert to English
            self.selected_lang.set("English")
            self.settings.language = "English"
    
    def _toggle_debug(self) -> None:
        """Toggle debug mode."""
        self.settings.debug_enabled = self.debug_enabled.get()
        self.settings.apply_debug_mode()
    
    def _change_transparency(self) -> None:
        percent = self.transparency_var.get()
        self.settings.capture_transparency = percent
        self.settings.reveal_on_hover = self.reveal_on_hover.get()
        if self.capture_window is not None:
            self.capture_window.reveal_on_hover = self.settings.reveal_on_hover
            self.capture_window.set_transparency(percent)
        if not self.settings.save_last_config():
            messagebox.showwarning("Settings", "Capture transparency applies only to this session.")

    def _configure_interval(self) -> None:
        """Open interval configuration dialog."""
        dialog = IntervalConfigDialog(self.root, self.capture_config)
        if dialog.show() and not self.settings.save_last_config():
            messagebox.showwarning("Settings", "Intervals apply only to this session.")

        # Update interval display after dialog closes
        self._show_interval_range()

    def _configure_post_processing(self) -> None:
        """Open post-processing configuration dialog."""
        dialog = PostProcessConfigDialog(self.root, self.capture_config, self.settings)
        dialog.show()

    def _save_settings(self) -> None:
        """Save current settings."""
        profile_name = simpledialog.askstring(
            "Save Settings",
            "Enter a name for this settings profile:",
            parent=self.root
        )
        
        if profile_name:
            # Update settings object
            self.settings.language = self.selected_lang.get()
            self.settings.debug_enabled = self.debug_enabled.get()
            self.settings.use_caption_mode = self.use_caption_mode.get()
            
            # Save
            if self.settings.save(profile_name):
                messagebox.showinfo(
                    "Settings Saved",
                    f"Settings saved as '{profile_name}'"
                )
            else:
                messagebox.showerror(
                    "Error",
                    "Failed to save settings"
                )
    
    def _load_settings_dialog(self) -> None:
        """Open settings loading dialog."""
        dialog = SettingsDialog(self.root, self.settings)
        if dialog.show():
            self._apply_settings()

    def _open_captures_folder(self) -> None:
        """Open captures folder."""
        try:
            self.file_manager.open_directory(self.file_manager.CAPTURES_DIR)
            self.status_var.set("Opened captures folder")
        except (OSError, tk.TclError) as e:
            self.logger.error(f"Error opening captures folder: {e}")
            messagebox.showerror("Error", f"Failed to open captures folder: {e!s}")
    
    def _open_log_folder(self) -> None:
        """Open logs folder."""
        try:
            self.file_manager.open_directory(self.file_manager.LOGS_DIR)
            self.status_var.set("Opened logs folder")
        except (OSError, tk.TclError) as e:
            self.logger.error(f"Error opening logs folder: {e}")
            messagebox.showerror("Error", f"Failed to open logs folder: {e!s}")
    
    def _show_about(self):
        """Show About dialog with information from version.txt."""
        about_text = f"""{app_info.app_name}
Version {app_info.version_string}

A tool for real-time capture and transcription of captions 
and subtitles from video conferencing applications.

Developed by: {app_info.author}
Website: {app_info.url}

Ctrl+Q controls capture while CaptiOCR has focus.
See Help → Privacy & Security for details.

© {datetime.now().year} - OCR caption capture solution"""

        messagebox.showinfo(f"About {app_info.app_name}", about_text)

    def _show_privacy_security(self) -> None:
        """Show a Privacy & Security disclosure dialog."""
        disclosure = (
            "Privacy & Security disclosure\n\n"
            "Hotkey:\n"
            "  Only Windows uses the optional 'keyboard' module for global\n"
            "  Ctrl+Q. If unavailable, Ctrl+Q works only when CaptiOCR\n"
            "  has focus. CaptiOCR does not log, store, or transmit\n"
            "  keystrokes.\n\n"
            "Screen capture:\n"
            "  Only the rectangular region you select is captured. OCR\n"
            "  runs locally via Tesseract \u2014 no images or text are sent\n"
            "  to any remote service.\n\n"
            "Local data:\n"
            "  Captures, logs, settings and downloaded language files\n"
            "  are stored under your local user data folder\n"
            "  (~/Library/Application Support/CaptiOCR on macOS,\n"
            "  %LOCALAPPDATA%\\CaptiOCR on Windows). You can delete\n"
            "  them at any time.\n\n"
            "More details: see SECURITY.md and PRIVACY.md in the repository."
        )
        messagebox.showinfo("Privacy & Security", disclosure)
    
    def _show_instructions(self) -> None:
        """Show instructions dialog with formatted content."""
        # Create custom dialog
        dialog = tk.Toplevel(self.root)
        dialog.title("CaptiOCR \u2014 Instructions")
        dialog.transient(self.root)
        dialog.grab_set()

        # Set size and center
        width, height = 560, 620
        x = (dialog.winfo_screenwidth() - width) // 2
        y = (dialog.winfo_screenheight() - height) // 2
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.minsize(480, 500)

        # Packed first so the text cannot push it out of the window.
        ttk.Button(dialog, text="Close", command=dialog.destroy).pack(side=tk.BOTTOM, pady=(4, 12))

        # Main frame
        frame = ttk.Frame(dialog, padding="16")
        frame.pack(fill=tk.BOTH, expand=True)

        text_widget = tk.Text(
            frame,
            wrap=tk.WORD,
            width=60,
            height=30,
            font=ui_font(10),
            padx=12,
            pady=8,
            spacing1=2,
            spacing3=2,
            borderwidth=0,
            highlightthickness=0,
        )
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(frame, command=text_widget.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget.config(yscrollcommand=scrollbar.set)

        # Configure text tags for formatting
        text_widget.tag_configure("heading", font=ui_font(13, "bold"), spacing1=10, spacing3=4)
        text_widget.tag_configure("section", font=ui_font(11, "bold"), spacing1=12, spacing3=2)
        text_widget.tag_configure("body", font=ui_font(10), spacing1=1, spacing3=1)
        text_widget.tag_configure("shortcut", font=native(("Menlo", 12), ("Consolas", 10)), foreground=LINK)
        text_widget.tag_configure("tip", font=ui_font(10, "italic"), foreground=native(MUTED, "#666666"))

        # Insert formatted content
        text_widget.insert(tk.END, "CaptiOCR Instructions\n", "heading")

        text_widget.insert(tk.END, "\nGetting Started\n", "section")
        text_widget.insert(tk.END, (
            "1.  Select the OCR language from the dropdown menu.\n"
            "2.  Click 'Start' to begin a capture session.\n"
            "3.  Draw a selection rectangle around the caption area\n"
            "     by clicking and dragging on screen.\n"
            "4.  Press Enter to confirm. OCR capture starts immediately.\n"
        ), "body")

        text_widget.insert(tk.END, "\nDuring Capture\n", "section")
        text_widget.insert(tk.END, (
            "5.  Drag the timer or border. Select Redraw to change\n"
            "     its size or display. Enter confirms and Esc restores it.\n"
            "     Locate highlights the area for 2.4 seconds.\n"
            "6.  Pause and Resume keep one file. The timer excludes pauses.\n"
            "7.  OCR shows the latest average word confidence.\n"
            "     The RAW file is saved automatically while capturing.\n"
        ), "body")

        text_widget.insert(tk.END, "\nStopping & Post-Processing\n", "section")
        text_widget.insert(tk.END, (
            "8.  Press the Stop button or Ctrl+Q to end capture.\n"
            "9.  Enter a name or leave it blank to process. Cancel keeps only RAW.\n"
            "10. Use File > Reprocess Capture to try different settings.\n"
        ), "body")

        text_widget.insert(tk.END, "\nKeyboard Shortcuts\n", "section")
        text_widget.insert(tk.END, "  Ctrl+Q", "shortcut")
        text_widget.insert(tk.END, "      Stop capture\n", "body")
        text_widget.insert(tk.END, "  Enter", "shortcut")
        text_widget.insert(tk.END, "        Confirm selection area\n", "body")
        text_widget.insert(tk.END, "  Escape", "shortcut")
        text_widget.insert(tk.END, "       Cancel selection\n", "body")

        text_widget.insert(tk.END, "\nSettings\n", "section")
        text_widget.insert(tk.END, (
            "  \u2022  Settings \u2192 Configure Capture Interval\n"
            "     Default range is 3 to 6 seconds. Visual checks are optional.\n"
            "  \u2022  Settings \u2192 Configure Post-Processing\n"
            "     Adjust overlap and isolated border noise filtering.\n"
        ), "body")

        text_widget.insert(tk.END, "\nTips\n", "section")
        text_widget.insert(tk.END, (
            "  \u2022  Place the selection box tightly around the subtitle\n"
            "     area for best OCR accuracy.\n"
            "  \u2022  Use Caption Mode (enabled by default) for subtitle-\n"
            "     optimized OCR settings.\n"
            "  \u2022  The raw file is a faithful OCR log \u2014 it is never\n"
            "     modified after capture. Post-processing creates a\n"
            "     separate clean file that can always be regenerated.\n"
        ), "tip")

        text_widget.config(state=tk.DISABLED)
    
    def on_closing(self) -> None:
        """Handle window closing."""
        self.logger.info("Application closing")
        self._shutting_down = True

        try:
            # Stop any active capture (skip Save As dialog during shutdown)
            if self.is_capturing:
                self._stop_capture()
                return

            if self._hotkey is not None:
                try:
                    keyboard.remove_hotkey(self._hotkey)
                except Exception:
                    self.logger.warning("Error removing Ctrl+Q", exc_info=True)

            # Save current settings as last configuration
            self.settings.save_last_config()

            # Destroy windows
            if self.selection_window:
                self.selection_window.destroy()
            if self.capture_window:
                self.capture_window.destroy()

            # Destroy main window
            if sys.platform == "darwin":
                self._click_forwarder.remove()
            self.root.destroy()

        except Exception:
            self.logger.exception("Error during shutdown")
            self.root.destroy()
    
    def run(self) -> None:
        """Run the application."""
        self.logger.info("Starting main event loop")
        self.root.mainloop()