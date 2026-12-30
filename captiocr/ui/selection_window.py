"""
Selection window for choosing capture area.
"""
import sys
import tkinter as tk
from collections.abc import Callable

from .base_window import BaseWindow
from .macos_widgets import HUD, HUD_BORDER, HUD_CONTROL, HUD_CONTROL_ACTIVE, Card, RoundedButton, accept_first_click
from .theme import ACCENT, ACCENT_ACTIVE, native, ui_font
from .widgets import ColorButton
from ..config.constants import SELECTION_WINDOW_ALPHA, SELECTION_WINDOW_COLOR, MIN_CAPTURE_AREA_SIZE


class SelectionWindow(BaseWindow):
    """Fullscreen overlay window for area selection across multiple monitors."""
    
    def __init__(self, parent: tk.Tk, monitor_manager=None, settings=None):
        """Initialize selection window."""
        super().__init__(parent, "Area Selection")
        self._focus_id = None
        self._error_id = None
        
        # Monitor management
        self.monitor_manager = monitor_manager
        self.settings = settings
        
        # Selection state
        self.start_x: int | None = None
        self.start_y: int | None = None
        self.rect_id: int | None = None
        self.selection_area: tuple[int, int, int, int] | None = None
        
        # Callbacks
        self.on_selection_complete: Callable[[tuple[int, int, int, int], float], None] | None = None
        self.on_selection_cancelled: Callable[[], None] | None = None
        
        # Get virtual desktop dimensions
        if self.monitor_manager:
            self.virtual_bounds = self.monitor_manager.get_virtual_screen_bounds()
            self.logger.info(f"Virtual desktop: {self.virtual_bounds}")
            self.logger.info(f"Found {self.monitor_manager.get_monitor_count()} monitor(s)")
        else:
            # Fallback to single monitor
            parent.update()
            self.virtual_bounds = (0, 0, parent.winfo_screenwidth(), parent.winfo_screenheight())
            self.logger.warning("No monitor manager available, using single monitor fallback")
        
        # For backward compatibility, set screen dimensions
        self.screen_width = self.virtual_bounds[2]  # width
        self.screen_height = self.virtual_bounds[3]  # height
        
        # Don't set a default scale factor - we'll get the correct one per-monitor from settings
        self.scale_factor = None
        
        self.logger.info(f"Selection window will cover: {self.virtual_bounds}")
        if self.monitor_manager:
            self.logger.info("Per-monitor DPI scaling will be used")
        else:
            self.logger.info("Fallback DPI scale factor: 1.0")
    
    def show(self) -> None:
        """Show the selection window."""
        # Create fullscreen window
        self.create_window()
        
        # Configure window to cover virtual desktop
        x, y, width, height = self.virtual_bounds
        
        self.window.attributes('-fullscreen', False)  # Don't use fullscreen mode
        self.window.attributes('-alpha', SELECTION_WINDOW_ALPHA)
        self.window.attributes('-topmost', True)
        self.window.overrideredirect(True)
        self.window.configure(bg=SELECTION_WINDOW_COLOR)
        
        # Set geometry to cover virtual desktop (all monitors)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        
        # Create canvas
        self.canvas = tk.Canvas(
            self.window,
            highlightthickness=0,
            bg=SELECTION_WINDOW_COLOR,
            cursor='cross'
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        if sys.platform == "darwin":
            accept_first_click(self.canvas)
        # Bind mouse events
        self.canvas.bind('<ButtonPress-1>', self._on_mouse_down)
        self.canvas.bind('<B1-Motion>', self._on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_mouse_up)

        # IMPORTANTE: Bind su window, non su self
        self.window.bind('<Return>', self._on_confirm)
        self.window.bind('<Escape>', self._on_cancel)

        # Right-click cancels: Button-3 on Windows/X11, Button-2 on macOS aqua
        self.window.bind('<Button-3>', self._on_cancel)
        self.window.bind('<Button-2>', self._on_cancel)

        # Double-click confirms — needed on macOS where borderless
        # (overrideredirect) windows may not receive keyboard events
        double_click = '<<DoubleClick>>' if sys.platform == "darwin" else '<Double-Button-1>'
        self.canvas.bind(double_click, self._on_confirm)
        
        # Add instructions
        self._add_instructions()
        
        # Protocol handler for window close (may not work with overrideredirect)
        try:
            self.window.protocol("WM_DELETE_WINDOW", self._on_cancel)
        except (tk.TclError, RuntimeError) as e:
            self.logger.debug(f"Could not set WM_DELETE_WINDOW protocol: {e}")
        
        # Force focus on window (like original)
        self.window.lift()
        self.window.focus_force()
        
        # Don't use grab_set() as it can interfere with key events
        # Update window and give focus time to settle
        self.window.update_idletasks()
        self._focus_id = self.window.after(100, self.window.focus_force)
        
        # Show window
        super().show()
    
    def _add_instructions(self) -> None:
        """Add instruction text to the window."""
        if sys.platform == "darwin" and self.monitor_manager:
            self._add_macos_instructions()
            return

        instructions = """Click and drag to select capture area.
Press ESC or right-click to cancel.
Press Enter or double-click to confirm selection."""

        if self.monitor_manager:
            # Add instructions for each monitor
            for monitor in self.monitor_manager.monitors:
                label = tk.Label(
                    self.window,
                    text=instructions,
                    bg='yellow',
                    font=('Arial', 12),
                    justify=tk.CENTER
                )
                
                # Position at bottom of each monitor, adjusted for virtual screen offset
                label_x = monitor.x + monitor.width // 2 - self.virtual_bounds[0]
                label_y = monitor.y + monitor.height - 50 - self.virtual_bounds[1]
                
                label.place(x=label_x, y=label_y, anchor=tk.S)
            
            # Add cancel/confirm buttons on primary monitor
            primary = self.monitor_manager.get_primary_monitor()
            if primary:
                btn_x = primary.x + primary.width - 100 - self.virtual_bounds[0]
                btn_y = primary.y + 20 - self.virtual_bounds[1]

                cancel_button = ColorButton(
                    self.window,
                    text="Cancel (ESC)",
                    command=self._on_cancel,
                    bg='red',
                    fg='white',
                    font=('Arial', 10, 'bold')
                )
                cancel_button.place(x=btn_x, y=btn_y)

                confirm_button = ColorButton(
                    self.window,
                    text="Confirm (Enter)",
                    command=self._on_confirm,
                    bg='green',
                    fg='white',
                    font=('Arial', 10, 'bold')
                )
                confirm_button.place(x=btn_x - 130, y=btn_y)
        else:
            # Fallback for single monitor
            self.instruction_label = tk.Label(
                self.window,
                text=instructions,
                bg='yellow',
                font=('Arial', 12),
                justify=tk.CENTER
            )
            self.instruction_label.place(relx=0.5, rely=0.95, anchor=tk.S)
            
            cancel_button = ColorButton(
                self.window,
                text="Cancel (ESC)",
                command=self._on_cancel,
                bg='red',
                fg='white',
                font=('Arial', 10, 'bold')
            )
            cancel_button.place(relx=0.95, rely=0.05, anchor=tk.NE)

            confirm_button = ColorButton(
                self.window,
                text="Confirm (Enter)",
                command=self._on_confirm,
                bg='green',
                fg='white',
                font=('Arial', 10, 'bold')
            )
            confirm_button.place(relx=0.85, rely=0.05, anchor=tk.NE)
    
    def _add_macos_instructions(self) -> None:
        """
        Show a dark panel on every display and the actions on the primary one.

        The panels are separate windows, so the dimmed overlay does not fade them.
        """
        primary = self.monitor_manager.get_primary_monitor()
        for monitor in self.monitor_manager.monitors:
            window = tk.Toplevel(self.window, bg="systemTransparent")
            window.overrideredirect(True)
            window.attributes("-transparent", True)
            window.attributes("-topmost", True)
            panel = Card(window, fill=HUD, border=HUD_BORDER, radius=12)
            panel.pack()
            tk.Label(panel, text="Drag to select the capture area", bg=HUD, fg="white",
                     font=ui_font(11, "bold")).pack(padx=20, pady=(12, 0))
            tk.Label(panel, text="Return or double-click to confirm · Esc or right-click to cancel",
                     bg=HUD, fg="white", font=ui_font(9)).pack(padx=20, pady=(2, 12))
            if monitor is primary:
                buttons = tk.Frame(panel, bg=HUD)
                buttons.pack(pady=(0, 12))
                RoundedButton(buttons, text="Cancel", command=self._on_cancel, width=9, bg=HUD_CONTROL,
                              activebackground=HUD_CONTROL_ACTIVE, fg="white").pack(side=tk.LEFT, padx=4)
                RoundedButton(buttons, text="Confirm", command=self._on_confirm, width=9, bg=ACCENT,
                              activebackground=ACCENT_ACTIVE, fg="white").pack(side=tk.LEFT, padx=4)
            window.update_idletasks()
            x = monitor.x + (monitor.width - window.winfo_reqwidth()) // 2
            # Captions usually sit at the bottom, so keep that part of the display free.
            window.geometry(f"+{x}+{monitor.y + 60}")
            # A transient is a native child window, so clicks on the overlay cannot cover it.
            window.transient(self.window)

    def _on_mouse_down(self, event) -> None:
        """Handle mouse button press."""
        # Convert canvas coordinates to screen coordinates  
        screen_x = event.x + self.virtual_bounds[0]
        screen_y = event.y + self.virtual_bounds[1]
        
        self.start_x = screen_x
        self.start_y = screen_y
        
        # Delete any existing rectangle
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        
        # Create new rectangle (use canvas coordinates for drawing)
        self.rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline=native(ACCENT, 'red'), width=2, tags="selection"
        )
        
        # Log which monitor the selection started on
        if self.monitor_manager:
            monitor = self.monitor_manager.get_monitor_from_point(screen_x, screen_y)
            if monitor:
                self.logger.info(f"Selection started on {monitor.name} at ({screen_x}, {screen_y})")
                self.logger.info(f"Monitor info: bounds={monitor.bounds}, DPI={monitor.dpi}, Scale={monitor.scale_factor}")
        else:
            self.logger.info(f"Selection started at: ({screen_x}, {screen_y})")
    
    def _on_mouse_drag(self, event) -> None:
        """Handle mouse drag."""
        if self.rect_id and self.start_x is not None:
            # Convert start position to canvas coordinates
            start_canvas_x = self.start_x - self.virtual_bounds[0]
            start_canvas_y = self.start_y - self.virtual_bounds[1]
            
            # Update rectangle
            self.canvas.coords(
                self.rect_id,
                start_canvas_x, start_canvas_y, event.x, event.y
            )
            
            # Add fill for better visibility
            self.canvas.itemconfig(
                self.rect_id,
                fill=native(ACCENT, 'red'), stipple='gray50'
            )
    
    def _on_mouse_up(self, event) -> None:
        """Handle mouse button release."""
        if self.rect_id and self.start_x is not None and self.start_y is not None:
            # Convert to screen coordinates
            end_x = event.x + self.virtual_bounds[0]
            end_y = event.y + self.virtual_bounds[1]
            
            # Calculate final coordinates in screen space
            x1 = min(self.start_x, end_x)
            y1 = min(self.start_y, end_y)
            x2 = max(self.start_x, end_x)
            y2 = max(self.start_y, end_y)

            # Ignore plain clicks (no real drag) so a double-click used to
            # confirm does not overwrite a valid selection with a tiny rect
            if (x2 - x1) < 5 and (y2 - y1) < 5:
                if self.rect_id:
                    self.canvas.delete(self.rect_id)
                    self.rect_id = None
                return

            # Update rectangle appearance
            self.canvas.itemconfig(
                self.rect_id,
                outline=native(ACCENT, 'green'), width=3
            )

            # Store selection in screen coordinates
            self.selection_area = (x1, y1, x2, y2)
            
            # Log selection info
            if self.monitor_manager:
                monitor = self.monitor_manager.get_monitor_from_point(x1, y1)
                if monitor:
                    self.logger.debug(f"Selection ended on {monitor.name}: {self.selection_area}")
            else:
                self.logger.debug(f"Selection ended at: ({end_x}, {end_y})")
                self.logger.debug(f"Selection area: {self.selection_area}")
    
    def _on_confirm(self, event=None) -> None:
        """Handle selection confirmation."""
        if not self.selection_area:
            return

        x1, y1, x2, y2 = self.selection_area
        
        # Calculate sizes in logical pixels
        logical_width, logical_height = x2 - x1, y2 - y1
        
        # Use scale factor from monitor manager or settings based on coordinates
        center_x = (x1 + x2) // 2
        center_y = (y1 + y2) // 2
        
        if self.monitor_manager:
            # Prefer monitor manager for accurate per-monitor DPI
            scale_factor = self.monitor_manager.get_scale_factor_for_point(center_x, center_y)
            self.logger.info(f"Using scale factor {scale_factor} from monitor manager for center coordinates ({center_x}, {center_y})")
        elif self.settings:
            # Fallback to settings if no monitor manager available
            scale_factor = self.settings.get_scale_factor_for_coordinates(center_x, center_y)
            self.logger.info(f"Using scale factor {scale_factor} from settings based on center coordinates ({center_x}, {center_y})")
        else:
            scale_factor = 1.0
            self.logger.info("No monitor manager or settings available, using default scale factor 1.0")
        
        # With DPI awareness enabled, coordinates are already in physical pixels
        # We don't need to apply scale factor for ImageGrab
        capture_area = (x1, y1, x2, y2)
        
        # Calculate physical size for validation (already in physical pixels)
        physical_width = logical_width  # These are actually physical pixels now
        physical_height = logical_height
        
        error = None
        if physical_width < MIN_CAPTURE_AREA_SIZE or physical_height < MIN_CAPTURE_AREA_SIZE:
            error = f"Minimum size is {MIN_CAPTURE_AREA_SIZE} × {MIN_CAPTURE_AREA_SIZE} pixels."
        elif self.monitor_manager and not self.monitor_manager.validate_capture_area(capture_area):
            error = "Keep the whole selection on visible displays."
        if error:
            self.canvas.delete("error")
            self.canvas.create_text(
                center_x - self.virtual_bounds[0], center_y - self.virtual_bounds[1],
                text=error, fill="white", font=ui_font(13, "bold"), tags="error"
            )
            if self._error_id is not None:
                self.window.after_cancel(self._error_id)
            self._error_id = self.window.after(3000, self.canvas.delete, "error")
            return

        self.logger.info(
            f"Selection confirmed:\n"
            f"  Screen coords: {self.selection_area}\n"
            f"  Capture area: {capture_area}\n"
            f"  Detected scale factor: {scale_factor:.2f} (not applied due to DPI awareness)"
        )

        # Hide window so it doesn't appear in capture
        try:
            self.window.grab_release()
        except (tk.TclError, RuntimeError) as e:
            self.logger.debug(f"Could not release grab (may not have been set): {e}")
        self.destroy()
        if self.on_selection_complete:
            self.on_selection_complete(capture_area, scale_factor)

    def _on_cancel(self, event=None) -> None:
        self.destroy()
        if self.on_selection_cancelled:
            self.on_selection_cancelled()

    def destroy(self) -> None:
        if self._window_exists():
            for timer in (self._focus_id, self._error_id):
                if timer is not None:
                    self.window.after_cancel(timer)
        super().destroy()
