# Privacy Policy

CaptiOCR is a **local-only** desktop application. It does not create
user accounts, does not require sign-in, and does not transmit captured
content to any remote service.

## What CaptiOCR processes

* **Screen pixels.** The Windows capture backend may read the virtual desktop in memory
  before cropping. Only your selected area goes to local Tesseract. Temporary OCR input and
  output files may be created by the OCR wrapper. Optional visual polling retains the last
  selected image in memory for comparison during capture.
* **Recognized text.** RAW and processed text are stored locally. The preview shows the latest
  reading. Word confidence is used for display only.
* **Global shortcut.** The Windows keyboard hook detects Ctrl+Q. CaptiOCR does not save keystrokes.

## What CaptiOCR stores on disk

The default location is your local user data folder. Existing nonempty data folders next
to the application take precedence. Check **Open captures** for the active location.
If you store files in a synchronized folder, your sync provider may copy them to other devices.

* Windows: `%LOCALAPPDATA%\CaptiOCR\`
* Other OSes: `~/.captiocr/`

You can override the location by setting the `CAPTIOCR_USER_DATA`
environment variable.

The following subfolders are created on first run:

| Folder      | Contents                                                     |
| ----------- | ------------------------------------------------------------ |
| `captures/` | Timestamped `.txt` files containing captured text            |
| `config/`   | JSON files with your saved settings/profiles                 |
| `logs/`     | Operational diagnostics without OCR text excerpts                      |
| `tessdata/` | Tesseract language models you downloaded from inside the app |

RAW files include timestamps, settings, area coordinates and capture counters. Earlier versions
may have included caption excerpts in debug logs. Review existing logs before sharing them.
New diagnostics omit the caption text but may include local paths and display information.

You can delete any of these folders at any time. CaptiOCR will recreate
them on the next run.

## What CaptiOCR sends over the network

The update checker contacts GitHub on startup and on manual checks. Optional language downloads
retrieve OCR models from GitHub. Installing Tesseract from the app can use Windows Package Manager
or the configured installer download. These operations do not require your captured text or images.

## What CaptiOCR does **not** do

* It does not save a keystroke history, a recording of your desktop or meeting audio.
* It does not collect telemetry or analytics.
* It does not upload captures, screenshots, or logs anywhere.

## Retention

Captures are retained until you delete them. The application prunes older logs on startup.
Deleting a processed transcript leaves the original RAW file in place.

## Contact

See `SECURITY.md` for how to report a privacy or security issue.
