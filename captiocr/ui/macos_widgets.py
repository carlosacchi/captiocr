"""
Canvas widgets that give the macOS version its rounded, native-looking controls.

Aqua ignores the background of tk.Button and draws ttk buttons at one fixed
height. Canvas shapes are antialiased, sharp on Retina displays and accept the
semantic system colors, so they also follow the light and dark appearance.
"""
import os
import time
import tkinter as tk
from collections import deque
from tkinter import font as tkfont

from .theme import ui_font

CARD_BORDER = "systemWindowBackgroundColor3"
CONTROL = "systemWindowBackgroundColor3"
CONTROL_ACTIVE = "systemWindowBackgroundColor5"
DISABLED_INK = "systemTertiaryLabelColor"

# Overlay panels stay dark in both appearances, like the system screenshot toolbar.
HUD = "#2c2c2e"
HUD_BORDER = "#48484a"
HUD_CONTROL = "#505054"
HUD_CONTROL_ACTIVE = "#6e6e73"


def rounded_rect(canvas, x1, y1, x2, y2, radius, color):
    """Draw a filled rounded rectangle. A thick round-joined outline forms the corners."""
    radius = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    left, top, right, bottom = x1 + radius, y1 + radius, x2 - radius, y2 - radius
    return canvas.create_polygon(
        left, top, right, top, right, bottom, left, bottom,
        fill=color, outline=color, width=2 * radius, joinstyle=tk.ROUND,
    )


FORWARDED = "CaptiOCRForwarded"


def accept_first_click(widget):
    """
    Let ClickForwarder be the only source of left button events for this widget.

    Bind <<DoubleClick>> instead of <Double-Button-1>, which Tk cannot tell apart here
    because it also counts the copies that are filtered out.
    """
    widget.first_click = True
    # Without an installed forwarder the tag has no bindings and Tk events work as usual.
    widget.bindtags((FORWARDED, *widget.bindtags()))


class ClickForwarder:
    """
    Deliver clicks that Tk drops or sends to the wrong window.

    Tk on macOS can ignore the press that activates the application, or deliver a
    press without the motion and release that follow. After a click on the borderless
    capture toolbar it can also keep sending presses there, which leaves the main
    window dead. An AppKit monitor sees every event and its window.

    Widgets passed to accept_first_click() receive only the events forwarded here, so
    nothing is lost, repeated or late. Other widgets keep the Tk events, except for a
    press that Tk sent to the wrong window.

    The monitor runs while tkinter has released the interpreter lock, where any Tk
    call aborts the process. It only queues the event and wakes Tk through a pipe.
    """

    def __init__(self, root):
        self._root = root
        self._target = None
        self._monitor = None
        self._pipe = None
        self._events = deque()
        self._tk_presses = deque()
        self._forwarding = False

    def install(self):
        """Start monitoring. Raises ImportError when PyObjC is unavailable."""
        from AppKit import (
            NSApp,
            NSEvent,
            NSEventMaskLeftMouseDown,
            NSEventMaskLeftMouseDragged,
            NSEventMaskLeftMouseUp,
            NSScreen,
        )

        def monitor(event):
            window = event.window()
            # Native alerts block the other windows, so they must stay blocked here.
            if window is not None and NSApp().modalWindow() is None:
                point = window.convertPointToScreen_(event.locationInWindow())
                # AppKit counts from the bottom of the primary display, Tk from its top.
                height = NSScreen.screens()[0].frame().size.height
                frame = window.frame()
                edges = (frame.origin.x, frame.origin.x + frame.size.width, height - frame.origin.y)
                self._events.append((event.type(), int(point.x), int(height - point.y), time.monotonic(), edges,
                                     event.clickCount()))
                try:
                    os.write(self._pipe[1], b"x")
                except BlockingIOError:
                    pass  # Tk already has a pending wake-up.
            return event

        self._pipe = os.pipe()
        for descriptor in self._pipe:
            os.set_blocking(descriptor, False)
        self._root.tk.createfilehandler(self._pipe[0], tk.READABLE, self._wake)
        self._root.bind_all("<ButtonPress-1>", self._on_tk_press, add="+")
        for sequence in ("<ButtonPress-1>", "<B1-Motion>", "<ButtonRelease-1>"):
            self._root.bind_class(FORWARDED, sequence, self._filter)
        mask = NSEventMaskLeftMouseDown | NSEventMaskLeftMouseDragged | NSEventMaskLeftMouseUp
        self._monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(mask, monitor)

    def remove(self):
        if self._monitor is not None:
            from AppKit import NSEvent
            NSEvent.removeMonitor_(self._monitor)
            self._monitor = None
            self._root.tk.deletefilehandler(self._pipe[0])
            for descriptor in self._pipe:
                os.close(descriptor)

    def _on_tk_press(self, event):
        if not self._forwarding:
            self._tk_presses.append((time.monotonic(), event.widget))

    def _filter(self, event):
        """Block the Tk copy of an event on widgets that rely on forwarded ones."""
        if not self._forwarding:
            if event.type is tk.EventType.ButtonPress:
                self._on_tk_press(event)
            return "break"
        if event.type is not tk.EventType.ButtonPress:
            # The handler may open a dialog, whose own events are not forwarded copies.
            self._forwarding = False
        return None

    def _wake(self, descriptor, _mask):
        os.read(descriptor, 4096)
        while self._events:
            self._forward(*self._events.popleft())

    def _tk_receiver(self, since):
        """Tk runs its own copy of a press after the monitor and before the wake-up."""
        while self._tk_presses and self._tk_presses[0][0] < since:
            self._tk_presses.popleft()
        return self._tk_presses.popleft()[1] if self._tk_presses else None

    def _widget_at(self, x, y, edges):
        """Find the widget in the clicked native window, whatever Tk believes is on top."""
        pending = [self._root]
        while pending:
            widget = pending.pop()
            children = widget.winfo_children()
            pending.extend(children)
            if widget is not widget.winfo_toplevel() or not widget.winfo_viewable():
                continue
            left, bottom = widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height()
            found = (left, left + widget.winfo_width(), bottom)
            # The title bar makes only the top edge differ from the native frame.
            if all(abs(ours - native) <= 1 for ours, native in zip(found, edges)):
                return self._deepest(widget, x, y)
        return None

    @staticmethod
    def _deepest(widget, x, y):
        while True:
            for child in reversed(widget.winfo_children()):
                if (child is not child.winfo_toplevel() and child.winfo_viewable()
                        and 0 <= x - child.winfo_rootx() < child.winfo_width()
                        and 0 <= y - child.winfo_rooty() < child.winfo_height()):
                    widget = child
                    break
            else:
                return widget

    def _choose_target(self, x, y, when, edges):
        """Return the widget that still needs this press, or None."""
        receiver = self._tk_receiver(when)
        widget = self._widget_at(x, y, edges)
        if widget is None:
            return None
        grab = self._root.grab_current()
        if grab is not None and widget.winfo_toplevel() is not grab.winfo_toplevel():
            return None
        if getattr(widget, "first_click", False):
            return widget
        if isinstance(receiver, tk.Misc) and receiver.winfo_toplevel() is not widget.winfo_toplevel():
            return widget
        return None

    def _forward(self, kind, x, y, when, edges, clicks=1):
        """Generate the Tk event for an AppKit left button type: 1 down, 2 up, 6 dragged."""
        try:
            if kind == 1:
                self._target = None
                self._target = self._choose_target(x, y, when, edges)
            target = self._target
            if target is None:
                return
            position = {"x": x - target.winfo_rootx(), "y": y - target.winfo_rooty(), "rootx": x, "rooty": y}
            if kind == 2:
                self._target = None
            first_click = getattr(target, "first_click", False)
            if kind == 1 and not first_click:
                # Standard buttons run only while they believe the pointer is inside.
                target.event_generate("<Enter>", **position)
            self._forwarding = kind == 1 or first_click
            try:
                name = {1: "<ButtonPress-1>", 2: "<ButtonRelease-1>", 6: "<B1-Motion>"}[kind]
                target.event_generate(name, **position)
            finally:
                self._forwarding = False
            if kind == 1 and clicks == 2 and first_click:
                target.event_generate("<<DoubleClick>>", **position)
        except (tk.TclError, KeyError):
            # The widget is gone or belongs to a native Tk menu.
            self._target = None


class Card(tk.Canvas):
    """A rounded panel. Pack children into it with at least a few pixels of padding."""

    def __init__(self, master, fill, border=CARD_BORDER, radius=10, **kwargs):
        kwargs.setdefault("bg", master["bg"])
        super().__init__(master, highlightthickness=0, borderwidth=0, **kwargs)
        self.fill = fill
        self._border = border
        self._radius = radius
        self.bind("<Configure>", self._draw)

    def _draw(self, event):
        self.delete("all")
        rounded_rect(self, 0, 0, event.width, event.height, self._radius, self._border)
        rounded_rect(self, 1, 1, event.width - 1, event.height - 1, self._radius - 1, self.fill)


class RoundedButton(tk.Canvas):
    """
    Push button that accepts the tk.Button options used in this app.

    The command fires once per press, when the release lands inside the widget.
    It never depends on Enter/Leave events, which are unreliable on macOS.
    """

    def __init__(self, master, text="", command=None, bg=CONTROL, activebackground=CONTROL_ACTIVE,
                 fg="systemLabelColor", font=None, width=0, padx=12, pady=6, radius=7):
        self._font = tkfont.Font(master, font=font or ui_font(10))
        self._look = {"text": text, "command": command, "bg": bg, "fg": fg,
                         "activebackground": activebackground, "state": tk.NORMAL, "width": width}
        self._padx, self._radius = padx, radius
        self._pressed = False
        super().__init__(master, bg=getattr(master, "fill", None) or master["bg"], highlightthickness=0,
                         borderwidth=0, width=self._text_width(),
                         height=self._font.metrics("linespace") + 2 * pady)
        self.bind("<Configure>", self._draw)
        accept_first_click(self)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _text_width(self):
        # Like tk.Button, width counts average characters and is a minimum.
        text = max(self._font.measure(self._look["text"]), self._font.measure("0") * self._look["width"])
        return text + 2 * self._padx

    def configure(self, **options):
        unknown = options.keys() - self._look.keys()
        if unknown:
            raise tk.TclError(f"unknown option {', '.join(sorted(unknown))}")
        self._look.update(options)
        super().configure(width=self._text_width())
        self._draw()

    config = configure

    def cget(self, key):
        return self._look[key] if key in self._look else super().cget(key)

    __getitem__ = cget

    def _draw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        options = self._look
        disabled = options["state"] == tk.DISABLED
        fill = CONTROL if disabled else options["activebackground" if self._pressed else "bg"]
        self.delete("all")
        rounded_rect(self, 0, 0, width, height, self._radius, fill)
        self.create_text(width / 2, height / 2, text=options["text"], font=self._font,
                         fill=DISABLED_INK if disabled else options["fg"])

    def _on_press(self, _event):
        if self._look["state"] != tk.DISABLED:
            self._pressed = True
            self._draw()

    def _on_release(self, event):
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        pressed, self._pressed = self._pressed, False
        self._draw()
        if pressed and inside and self._look["state"] != tk.DISABLED and self._look["command"]:
            self._look["command"]()


class SegmentedControl(tk.Canvas):
    """Mutually exclusive choices bound to a Tk variable."""

    HEIGHT = 26

    def __init__(self, master, choices, variable, command=None, segment_width=84):
        super().__init__(master, bg=getattr(master, "fill", None) or master["bg"], highlightthickness=0,
                         borderwidth=0, width=segment_width * len(choices), height=self.HEIGHT)
        self._choices = choices
        self._variable = variable
        self._command = command
        self._state = tk.NORMAL
        self._trace = variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Configure>", self._draw)
        self.bind("<ButtonRelease-1>", self._on_release)
        accept_first_click(self)
        self.bind("<Destroy>", lambda _event: variable.trace_remove("write", self._trace))
        # The thumb has no matching system color, so it is redrawn when the appearance changes.
        for event in ("<<LightAqua>>", "<<DarkAqua>>"):
            self.winfo_toplevel().bind(event, self._draw, add="+")

    def configure(self, **options):
        if "state" in options:
            self._state = options.pop("state")
            self._draw()
        if options:
            super().configure(**options)

    config = configure

    def _draw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1:
            return
        dark = self.tk.getboolean(
            self.tk.call("::tk::unsupported::MacWindowStyle", "isdark", self.winfo_toplevel()))
        disabled = self._state == tk.DISABLED
        step = width / len(self._choices)
        self.delete("all")
        rounded_rect(self, 0, 0, width, height, 7, CONTROL)
        for index, (title, value) in enumerate(self._choices):
            selected = value == self._variable.get()
            if selected:
                rounded_rect(self, index * step + 2, 2, (index + 1) * step - 2, height - 2, 5,
                             "#77777b" if dark else "#ffffff")
            self.create_text((index + 0.5) * step, height / 2, text=title, font=ui_font(10),
                             fill=DISABLED_INK if disabled else "systemLabelColor")

    def _on_release(self, event):
        width = self.winfo_width()
        if self._state == tk.DISABLED or not (0 <= event.x < width and 0 <= event.y < self.winfo_height()):
            return
        value = self._choices[event.x * len(self._choices) // width][1]
        if value != self._variable.get():
            self._variable.set(value)
            if self._command:
                self._command()
