"""Capture outline with a separate, independently sized toolbar."""
import ctypes
import sys
import tkinter as tk

from ..config.constants import DEFAULT_CAPTURE_TRANSPARENCY
from .base_window import BaseWindow
from .widgets import ColorButton


class CaptureWindow(BaseWindow):
    BORDER = 4
    LOCATE_MS = 2400
    OUTLINE = "#3478da"

    def __init__(self, parent, capture_area, monitor_manager, transparency=DEFAULT_CAPTURE_TRANSPARENCY):
        super().__init__(parent, "Capture Area")
        self.capture_area = capture_area
        self.monitors = monitor_manager
        self.transparency = transparency
        self.reveal_on_hover = False
        self._hovered = False
        self.on_position_changed = None
        self.on_redraw = None
        self.on_pause = None
        self.on_drag = None
        self.on_stop = None
        self.toolbar = None
        self._drag = None
        self._refresh_id = None
        self._locate_id = None

    def show(self):
        if not self._window_exists():
            self.create_window()
            self.toolbar = tk.Toplevel(self.window, bg="#172943")
            for window in (self.window, self.toolbar):
                window.withdraw()
                window.overrideredirect(True)
                window.attributes("-topmost", True)
            # The transparent center does not tint the captions.
            self.window.configure(cursor="fleur", highlightthickness=self.BORDER,
                                  highlightbackground=self.OUTLINE)
            if sys.platform == "darwin":
                self.window.attributes("-transparent", True)
                self.window.configure(bg="systemTransparent")
            else:
                self.window.configure(bg="#00ff01")
                self.window.attributes("-transparentcolor", "#00ff01")
            self.set_transparency(self.transparency)
            self.toolbar.bind("<Enter>", self._toolbar_enter)
            self.toolbar.bind("<Leave>", self._toolbar_leave)
            self._button("STOP", self.on_stop, "#ba303d")
            self._button("Redraw", self.on_redraw, "#315175")
            self.pause_button = self._button("Pause", self.on_pause, "#315175")
            self.pause_button.config(width=7)
            self.handle = tk.Label(self.toolbar, text="00:00:00", width=9, bg="#172943", fg="white",
                                   font=("Segoe UI", 9), cursor="fleur", padx=10)
            self.handle.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            # Windows passes clicks through the color-keyed center to the underlying app.
            for target in (self.handle, self.window):
                target.bind("<ButtonPress-1>", self._start_drag)
                target.bind("<B1-Motion>", self._drag_motion)
                target.bind("<ButtonRelease-1>", self._end_drag)
        self.window.deiconify()
        self._place(self.capture_area)
        if self._refresh_id is None:
            self._refresh_topmost()
        else:
            self._raise_overlay()

    def set_transparency(self, percent: int) -> None:
        """Fade the outline and controls together without tinting the OCR area."""
        self.transparency = percent
        self._apply_visibility()

    def _toolbar_enter(self, event):
        if not self._hovered:
            self._hovered = True
            if self.reveal_on_hover:
                self._apply_visibility()

    def _toolbar_leave(self, event):
        # Moving between child buttons must not flash the toolbar.
        if event.widget is self.toolbar:
            self._hovered = False
            if self.reveal_on_hover:
                self._apply_visibility()

    def _apply_visibility(self):
        alpha = 1.0 if self._locate_id is not None else (100 - self.transparency) / 100
        self.window.attributes("-alpha", alpha)
        self.toolbar.attributes("-alpha", 1.0 if self.reveal_on_hover and self._hovered else alpha)

    def locate(self):
        """Reveal the existing overlay without suspending capture or changing its bounds."""
        if not self._window_exists() or self.window.state() == "withdrawn":
            return
        if self._locate_id is not None:
            self.window.after_cancel(self._locate_id)
        self._locate_id = self.window.after(self.LOCATE_MS, self._finish_locate)
        self.window.configure(highlightbackground="#ffac14")
        self._apply_visibility()
        self._raise_overlay()

    def _finish_locate(self):
        self._locate_id = None
        self.window.configure(highlightbackground=self.OUTLINE)
        self._apply_visibility()

    def _button(self, label, action, color):
        button_type = ColorButton if sys.platform == "darwin" else tk.Button
        button = button_type(self.toolbar, text=label, command=action, bg=color, fg="white",
                           activebackground="#41628a", activeforeground="white", font=("Segoe UI", 9, "bold"),
                           padx=9, pady=3, relief=tk.FLAT, cursor="hand2")
        button.pack(side=tk.RIGHT, padx=2, pady=2)
        return button

    def refresh_position(self):
        if self._window_exists() and not self._drag:
            self._place(self.capture_area)

    def _place(self, area):
        x, y, right, bottom = area
        edge = self.BORDER
        self.window.geometry(f"{right-x+2*edge}x{bottom-y+2*edge}+{x-edge}+{y-edge}")
        self.toolbar.update_idletasks()
        width = self.toolbar.winfo_reqwidth()
        height = self.toolbar.winfo_reqheight()
        monitor = self.monitors.get_monitor_from_point(x, y)
        left = max(monitor.x, min(x, monitor.x + monitor.width - width))
        placements = ((left, y - height - edge), (left, bottom + edge), (right + edge, y), (x - width - edge, y))
        for tx, ty in placements:
            if self.monitors.validate_capture_area((tx, ty, tx + width, ty + height)):
                self.toolbar.geometry(f"+{tx}+{ty}")
                self.toolbar.deiconify()
                return
        # A full display leaves no room outside the OCR region. Main controls remain available.
        # Keep the mouse grab alive if the pointer crosses a display gap.
        if self._drag is None:
            self.toolbar.withdraw()

    def _start_drag(self, event):
        if self._drag is not None:
            return
        self.logger.debug("Capture drag started")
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
                    self._place(self.capture_area)
                    self.on_position_changed(self.capture_area)
            finally:
                self.on_drag(False)
                self.logger.debug("Capture drag ended, moved=%s", moved)
                self._raise_overlay()

    @staticmethod
    def _raise_without_focus(window):
        if sys.platform != "win32":
            return False
        frame = int(str(window.wm_frame()), 0)
        if not frame:
            return False
        # HWND_TOPMOST with SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE.
        return bool(ctypes.windll.user32.SetWindowPos(
            ctypes.c_void_p(frame), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010
        ))

    def _raise_overlay(self):
        for window in (self.window, self.toolbar):
            if window.state() == "withdrawn":
                continue
            try:
                if self._raise_without_focus(window):
                    continue
            except (AttributeError, OSError, ValueError, ctypes.ArgumentError, tk.TclError) as exc:
                self.logger.debug("Native window raise unavailable: %s", exc)
            window.attributes("-topmost", True)
            window.lift()

    def _refresh_topmost(self):
        self._refresh_id = None
        if self._window_exists() and self.window.state() != "withdrawn":
            self._raise_overlay()
            self._refresh_id = self.window.after(2000, self._refresh_topmost)

    def hide(self):
        if self._window_exists():
            if self._drag:
                self.capture_area = self._drag[2]
                self._drag = None
                self.on_drag(False)
            self._hovered = False
            if self._locate_id is not None:
                self.window.after_cancel(self._locate_id)
                self._finish_locate()
            elif self.reveal_on_hover:
                self._apply_visibility()
            if self._refresh_id is not None:
                self.window.after_cancel(self._refresh_id)
                self._refresh_id = None
            self.toolbar.withdraw()
        super().hide()
