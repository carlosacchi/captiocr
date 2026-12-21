"""Windows capture outline with a separate, independently sized toolbar."""
import tkinter as tk

from ..config.constants import DEFAULT_CAPTURE_TRANSPARENCY
from .base_window import BaseWindow


class CaptureWindow(BaseWindow):
    def __init__(self, parent, capture_area, monitor_manager, transparency=DEFAULT_CAPTURE_TRANSPARENCY):
        super().__init__(parent, "Capture Area")
        self.capture_area = capture_area
        self.monitors = monitor_manager
        self.transparency = transparency
        self.on_position_changed = None
        self.on_redraw = None
        self.on_pause = None
        self.on_drag = None
        self.on_stop = None
        self.toolbar = None
        self._drag = None
        self._refresh_id = None

    def show(self):
        if not self._window_exists():
            self.create_window()
            self.toolbar = tk.Toplevel(self.window, bg="#172943")
            for window in (self.window, self.toolbar):
                window.withdraw()
                window.overrideredirect(True)
                window.attributes("-topmost", True)
            # The transparent center does not tint the captions.
            self.window.configure(bg="#00ff01", highlightthickness=2, highlightbackground="#3478da")
            self.window.attributes("-transparentcolor", "#00ff01")
            self.set_transparency(self.transparency)
            self._button("STOP", self.on_stop, "#ba303d")
            self._button("Redraw", self.on_redraw, "#315175")
            self.pause_button = self._button("Pause", self.on_pause, "#315175")
            self.pause_button.config(width=7)
            self.handle = tk.Label(self.toolbar, text="00:00:00", width=9, bg="#172943", fg="white",
                                   font=("Segoe UI", 9), cursor="fleur", padx=10)
            self.handle.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.handle.bind("<ButtonPress-1>", self._start_drag)
            self.handle.bind("<B1-Motion>", self._drag_motion)
            self.handle.bind("<ButtonRelease-1>", self._end_drag)
        self.window.deiconify()
        self._place(self.capture_area)
        self._refresh_topmost()

    def set_transparency(self, percent: int) -> None:
        """Fade the outline and controls together without tinting the OCR area."""
        self.transparency = percent
        alpha = (100 - percent) / 100
        for window in (self.window, self.toolbar):
            window.attributes("-alpha", alpha)

    def _button(self, label, action, color):
        button = tk.Button(self.toolbar, text=label, command=action, bg=color, fg="white",
                           activebackground="#41628a", activeforeground="white", font=("Segoe UI", 9, "bold"),
                           padx=9, pady=3, relief=tk.FLAT, cursor="hand2")
        button.pack(side=tk.RIGHT, padx=2, pady=2)
        return button

    def _place(self, area):
        x, y, right, bottom = area
        self.window.geometry(f"{right-x+4}x{bottom-y+4}+{x-2}+{y-2}")
        self.toolbar.update_idletasks()
        width = self.toolbar.winfo_reqwidth()
        height = self.toolbar.winfo_reqheight()
        monitor = self.monitors.get_monitor_from_point(x, y)
        left = max(monitor.x, min(x, monitor.x + monitor.width - width))
        for tx, ty in ((left, y - height - 2), (left, bottom + 2), (right + 2, y), (x - width - 2, y)):
            if self.monitors.validate_capture_area((tx, ty, tx + width, ty + height)):
                self.toolbar.geometry(f"+{tx}+{ty}")
                self.toolbar.deiconify()
                return
        # A full display leaves no room outside the OCR region. Main controls remain available.
        self.toolbar.withdraw()

    def _start_drag(self, event):
        self.on_drag(True)
        self._drag = (event.x_root, event.y_root, self.capture_area)

    def _drag_motion(self, event):
        if self._drag is None:
            return
        start_x, start_y, (x, y, right, bottom) = self._drag
        dx, dy = event.x_root - start_x, event.y_root - start_y
        candidate = (x + dx, y + dy, right + dx, bottom + dy)
        if self.monitors.validate_capture_area(candidate):
            self.capture_area = candidate
            self._place(candidate)

    def _end_drag(self, event):
        if self._drag:
            moved = self._drag[2] != self.capture_area
            self._drag = None
            try:
                if moved:
                    self.on_position_changed(self.capture_area)
            finally:
                self.on_drag(False)

    def _refresh_topmost(self):
        if self._window_exists() and self.window.state() != "withdrawn":
            for window in (self.window, self.toolbar):
                window.attributes("-topmost", True)
            self._refresh_id = self.window.after(2000, self._refresh_topmost)

    def hide(self):
        if self._window_exists():
            if self._drag:
                self.capture_area = self._drag[2]
                self._drag = None
                self.on_drag(False)
            if self._refresh_id:
                self.window.after_cancel(self._refresh_id)
                self._refresh_id = None
            self.toolbar.withdraw()
        super().hide()
