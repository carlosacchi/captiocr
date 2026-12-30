"""Platform look: semantic system colors and fonts on macOS, fixed values elsewhere."""
import sys

MACOS = sys.platform == "darwin"


def native(mac, other):
    """Pick the macOS value or the one used on every other platform."""
    return mac if MACOS else other


def ui_font(size, *style, family="Segoe UI"):
    """Return a font for a size in 96 dpi points. Aqua draws 72 points per inch."""
    if MACOS:
        return (".AppleSystemUIFont", round(size * 4 / 3), *style)
    return (family, size, *style)


# "system..." names follow the light or dark appearance and the user's accent color.
SURFACE = native("systemWindowBackgroundColor", "#f5f7fb")
INK = native("systemLabelColor", "#172943")
MUTED = native("systemSecondaryLabelColor", "#475e78")
ACCENT = native("systemControlAccentColor", "#2159be")
ACCENT_ACTIVE = native("systemSelectedContentBackgroundColor", "#184596")
DANGER = native("systemSystemRedColor", "#ba303d")
DANGER_ACTIVE = native("#c9302c", "#942636")
LINK = native("systemLinkColor", "#0066CC")
CAPTION_INK = native("systemLabelColor", "black")
START_LABEL = native("Start Capture", "Start capture")
