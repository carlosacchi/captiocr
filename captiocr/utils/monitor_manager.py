"""
Monitor management for multi-monitor support.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import sys
import tkinter as tk
from dataclasses import dataclass

_WIN_API_ERRORS = (AttributeError, OSError, ctypes.ArgumentError, ValueError, OverflowError)


@dataclass
class MonitorInfo:
    """Information about a monitor."""
    handle: int
    name: str
    primary: bool
    x: int
    y: int
    width: int
    height: int
    work_x: int
    work_y: int
    work_width: int
    work_height: int
    dpi: int
    scale_factor: float
    
    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """Get monitor bounds as (x1, y1, x2, y2)."""
        return (self.x, self.y, self.x + self.width, self.y + self.height)
    
    @property
    def center(self) -> tuple[int, int]:
        """Get monitor center point."""
        return (self.x + self.width // 2, self.y + self.height // 2)


class MonitorManager:
    """Manage monitor information and DPI scaling with dynamic detection."""
    
    # Windows constants
    MONITOR_DEFAULTTONEAREST = 0x00000002
    MDT_EFFECTIVE_DPI = 0
    PROCESS_PER_MONITOR_DPI_AWARE = 2
    DEFAULT_DPI = 96
    
    def __init__(self):
        """Initialize monitor manager."""
        self.logger = logging.getLogger('CaptiOCR.MonitorManager')
        self.monitors: list[MonitorInfo] = []
        self._refresh_failed = False
        # Log current DPI awareness status
        self._log_dpi_awareness_status()
        # Don't set DPI awareness here - it should be set at application startup
        self.refresh_monitors()
    
    def _log_dpi_awareness_status(self):
        """Log current DPI awareness status for debugging."""
        if sys.platform != 'win32':
            self.logger.info("Non-Windows platform - DPI awareness not applicable")
            return

        # Try to get current DPI awareness context (Windows 10 1607+)
        try:
            get_context = ctypes.windll.user32.GetThreadDpiAwarenessContext
            get_context.restype = ctypes.c_void_p
            context = get_context()
            awareness = ctypes.windll.user32.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(context))
            awareness_names = {
                -1: "DPI_AWARENESS_INVALID",
                0: "DPI_AWARENESS_UNAWARE",
                1: "DPI_AWARENESS_SYSTEM_AWARE",
                2: "DPI_AWARENESS_PER_MONITOR_AWARE"
            }
            awareness_name = awareness_names.get(awareness, f"Unknown ({awareness})")
            self.logger.info(f"Current DPI awareness: {awareness_name}")
        except _WIN_API_ERRORS as e:
            self.logger.debug(f"Could not get DPI awareness context: {e}")

            # Fallback: check older API
            try:
                awareness = ctypes.c_int()
                result = ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(awareness))
                if result == 0:  # S_OK
                    awareness_names = {
                        0: "PROCESS_DPI_UNAWARE",
                        1: "PROCESS_SYSTEM_DPI_AWARE",
                        2: "PROCESS_PER_MONITOR_DPI_AWARE"
                    }
                    awareness_name = awareness_names.get(awareness.value, f"Unknown ({awareness.value})")
                    self.logger.info(f"Current DPI awareness: {awareness_name}")
            except _WIN_API_ERRORS as e2:
                self.logger.debug(f"Could not get DPI awareness (fallback): {e2}")

    def refresh_monitors(self) -> bool:
        """Publish only complete snapshots. Keep the last good layout on transient errors."""
        if sys.platform not in ("win32", "darwin"):
            if not self.monitors:
                self._add_default_monitor()
            return bool(self.monitors)

        try:
            detected = self._darwin_monitors() if sys.platform == "darwin" else self._enumerate_monitors()
        except (*_WIN_API_ERRORS, ImportError, RuntimeError) as exc:
            self.logger.debug("Display enumeration failed: %s", exc)
            detected = []
        if not detected:
            if not self._refresh_failed:
                self.logger.warning("Cannot refresh displays. Keeping the last known layout.")
            self._refresh_failed = True
            return False

        detected.sort(key=lambda m: (not m.primary, m.name, m.x, m.y))
        if detected != self.monitors or self._refresh_failed:
            self.monitors = detected
            self.logger.info("Display layout: %s", ", ".join(
                f"{m.name} {m.width}x{m.height} at ({m.x},{m.y}) {m.dpi} DPI" for m in detected
            ))
        self._refresh_failed = False
        return True

    def _darwin_monitors(self) -> list[MonitorInfo]:
        from AppKit import NSScreen

        screens = NSScreen.screens()
        if not screens:
            return []
        # AppKit measures upwards; Tk and screencapture start at the primary top left.
        primary = screens[0].frame()
        top = primary.origin.y + primary.size.height
        detected = []
        for index, screen in enumerate(screens):
            frame = screen.frame()
            visible = screen.visibleFrame()
            scale = float(screen.backingScaleFactor())
            if frame.size.width <= 0 or frame.size.height <= 0 or scale <= 0:
                raise ValueError("Invalid display geometry")
            detected.append(MonitorInfo(
                handle=index, name=f"Display {index + 1}", primary=index == 0,
                x=int(frame.origin.x - primary.origin.x),
                y=int(top - frame.origin.y - frame.size.height),
                width=int(frame.size.width), height=int(frame.size.height),
                work_x=int(visible.origin.x - primary.origin.x),
                work_y=int(top - visible.origin.y - visible.size.height),
                work_width=int(visible.size.width), work_height=int(visible.size.height),
                dpi=round(self.DEFAULT_DPI * scale), scale_factor=scale,
            ))
        return detected

    def _enumerate_monitors(self) -> list[MonitorInfo]:
        handles = []
        callback_type = ctypes.WINFUNCTYPE(
            ctypes.wintypes.BOOL, ctypes.wintypes.HANDLE, ctypes.wintypes.HDC,
            ctypes.POINTER(ctypes.wintypes.RECT), ctypes.wintypes.LPARAM,
        )

        @callback_type
        def collect(handle, _dc, _rect, _data):
            handles.append(handle)
            return True

        if not ctypes.windll.user32.EnumDisplayMonitors(0, 0, collect, 0):
            return []
        return [self._process_monitor(handle) for handle in handles]

    def _process_monitor(self, hMonitor: int) -> MonitorInfo:
        """Read geometry and effective DPI once per display."""
        # Get monitor info
        class MONITORINFOEX(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.wintypes.DWORD),
                ("rcMonitor", ctypes.wintypes.RECT),
                ("rcWork", ctypes.wintypes.RECT),
                ("dwFlags", ctypes.wintypes.DWORD),
                ("szDevice", ctypes.c_wchar * 32)
            ]

        info = MONITORINFOEX()
        info.cbSize = ctypes.sizeof(MONITORINFOEX)

        if not ctypes.windll.user32.GetMonitorInfoW(ctypes.wintypes.HANDLE(hMonitor), ctypes.byref(info)):
            raise ctypes.WinError()

        # Get DPI for this specific monitor
        dpi = self._get_monitor_dpi(hMonitor)

        # Create monitor info
        return MonitorInfo(
            handle=hMonitor,
            name=info.szDevice,
            primary=bool(info.dwFlags & 1),  # MONITORINFOF_PRIMARY
            x=info.rcMonitor.left,
            y=info.rcMonitor.top,
            width=info.rcMonitor.right - info.rcMonitor.left,
            height=info.rcMonitor.bottom - info.rcMonitor.top,
            work_x=info.rcWork.left,
            work_y=info.rcWork.top,
            work_width=info.rcWork.right - info.rcWork.left,
            work_height=info.rcWork.bottom - info.rcWork.top,
            dpi=dpi,
            scale_factor=dpi / self.DEFAULT_DPI
        )

    def _get_monitor_dpi(self, hMonitor: int) -> int:
        """Get DPI for a specific monitor with multiple fallback methods."""
        handle = ctypes.wintypes.HANDLE(hMonitor)
        try:
            dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
            status = ctypes.windll.shcore.GetDpiForMonitor(
                handle, self.MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
            )
            if status == 0 and dpi_x.value:
                return dpi_x.value
        except _WIN_API_ERRORS as exc:
            self.logger.debug("Cannot read effective DPI: %s", exc)

        try:
            scale = ctypes.c_uint()
            if ctypes.windll.shcore.GetScaleFactorForMonitor(handle, ctypes.byref(scale)) == 0 and scale.value:
                return round(self.DEFAULT_DPI * scale.value / 100)
        except _WIN_API_ERRORS as exc:
            self.logger.debug("Cannot read monitor scale: %s", exc)

        for previous in self.monitors:
            if previous.handle == hMonitor:
                return previous.dpi
        try:
            return ctypes.windll.user32.GetDpiForSystem() or self.DEFAULT_DPI
        except _WIN_API_ERRORS as exc:
            self.logger.debug("Cannot read system DPI: %s", exc)
            return self.DEFAULT_DPI

    def _add_default_monitor(self) -> None:
        """Add a default monitor when enumeration fails."""
        try:
            root = tk.Tk()
            root.withdraw()
            
            monitor = MonitorInfo(
                handle=0,
                name="Display",
                primary=True,
                x=0,
                y=0,
                width=root.winfo_screenwidth(),
                height=root.winfo_screenheight(),
                work_x=0,
                work_y=0,
                work_width=root.winfo_screenwidth(),
                work_height=root.winfo_screenheight(),
                dpi=self.DEFAULT_DPI,
                scale_factor=1.0
            )
            
            root.destroy()
            self.monitors.append(monitor)
            
        except (tk.TclError, RuntimeError) as e:
            self.logger.error(f"Error creating default monitor: {e}")

    def get_monitor_from_point(self, x: int, y: int) -> MonitorInfo | None:
        """
        Get the monitor containing a specific point.
        
        Args:
            x: X coordinate
            y: Y coordinate
            
        Returns:
            Monitor info or None
        """
        self.logger.debug(f"Finding monitor for point ({x}, {y})")
        
        for i, monitor in enumerate(self.monitors):
            bounds = (monitor.x, monitor.y, monitor.x + monitor.width, monitor.y + monitor.height)
            self.logger.debug(f"Monitor {i+1} ({monitor.name}): bounds {bounds}")
            
            if (monitor.x <= x < monitor.x + monitor.width and
                monitor.y <= y < monitor.y + monitor.height):
                self.logger.debug(f"Point ({x}, {y}) found on monitor {i+1}: {monitor.name}")
                return monitor
        
        # Return primary monitor if no match
        primary = self.get_primary_monitor()
        self.logger.debug(f"Point ({x}, {y}) not found on any monitor, returning primary: {primary.name if primary else 'None'}")
        return primary
    
    def get_primary_monitor(self) -> MonitorInfo | None:
        """Get the primary monitor."""
        for monitor in self.monitors:
            if monitor.primary:
                return monitor
        
        return self.monitors[0] if self.monitors else None
    
    def get_virtual_screen_bounds(self) -> tuple[int, int, int, int]:
        """
        Get the bounds of the virtual screen (all monitors combined).
        
        Returns:
            Tuple of (x, y, width, height) for virtual desktop
        """
        if not self.monitors:
            return (0, 0, 1920, 1080)  # Default fallback
        
        min_x = min(m.x for m in self.monitors)
        min_y = min(m.y for m in self.monitors)
        max_x = max(m.x + m.width for m in self.monitors)
        max_y = max(m.y + m.height for m in self.monitors)
        
        return (min_x, min_y, max_x - min_x, max_y - min_y)
    
    
    def validate_capture_area(self, capture_area: tuple[int, int, int, int]) -> bool:
        """
        Require full coverage by the union of displays, including negative origins.
        Sweep vertical strips to handle gaps, overlaps and mirrored screens.
        """
        if not capture_area or not self.monitors:
            return False
        left, top, right, bottom = capture_area
        if right <= left or bottom <= top:
            return False
        edges = {left}
        for m in self.monitors:
            edges.update(x for x in (m.x, m.x + m.width) if left < x < right)
        for x in edges:
            covered = top
            for y, end in sorted((m.y, m.y + m.height) for m in self.monitors if m.x <= x < m.x + m.width):
                if y > covered:
                    break
                covered = max(covered, end)
            if covered < bottom:
                return False
        return True

    def get_monitor_count(self) -> int:
        """Get the number of detected monitors."""
        return len(self.monitors)
    
    def has_multi_monitor(self) -> bool:
        """Check if system has multiple monitors."""
        return len(self.monitors) > 1
    
    def get_scale_factor_for_point(self, x: int, y: int) -> float:
        """
        Get the scale factor for a specific point based on which monitor contains it.
        
        Args:
            x: X coordinate
            y: Y coordinate
            
        Returns:
            Scale factor for the monitor containing the point
        """
        monitor = self.get_monitor_from_point(x, y)
        if monitor:
            self.logger.debug(f"Scale factor for point ({x}, {y}): {monitor.scale_factor} from monitor {monitor.name}")
            return monitor.scale_factor
        
        self.logger.warning(f"No monitor found for point ({x}, {y}), using default scale 1.0")
        return 1.0

    def get_system_dpi_scale(self) -> float:
        """Get the system DPI scale factor without changing process DPI awareness."""
        try:
            scale_factor = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100
            if scale_factor > 0:
                return scale_factor
        except _WIN_API_ERRORS as exc:
            self.logger.debug("Could not read the system scale factor: %s", exc)

        try:
            root = tk.Tk()
            try:
                root.withdraw()
                scale_factor = root.winfo_fpixels("1i") / 96.0
            finally:
                root.destroy()
            if scale_factor > 0:
                return scale_factor
        except (tk.TclError, RuntimeError) as exc:
            self.logger.debug("Could not read the Tk scale factor: %s", exc)
        return 1.0
