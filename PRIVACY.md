# Privacy Policy

CaptiOCR is a **local-only** desktop application. It does not create
user accounts, does not require sign-in, and does not transmit captured
content to any remote service.

## What CaptiOCR processes

* **Screen pixels** from the rectangular region you select. Pixels are
  fed to the local Tesseract OCR engine. On macOS, acquisition uses a temporary
  PNG that is deleted after loading. Normal capture does not retain screenshots.
* **Recognized text** is written to a timestamped RAW file with session settings,
  selected coordinates, area changes, OCR version and final counters. Processing
  creates a separate transcript. Cancelling the naming dialog retains RAW.
  Optional visual polling keeps the last compared pixels in memory during capture.
* The **`Ctrl+Q` keyboard event**, observed via a global hotkey hook on Windows.
  On macOS it is an in-app binding that requires CaptiOCR to have focus. No
  other keystrokes are inspected, logged, or transmitted.

## What CaptiOCR stores on disk

All files are stored under your local user data folder:

* Windows: `%LOCALAPPDATA%\CaptiOCR\`
* macOS: `~/Library/Application Support/CaptiOCR/`
* Other OSes: `~/.captiocr/`

You can override the location by setting the `CAPTIOCR_USER_DATA`
environment variable.

The following subfolders are created on first run:

| Folder      | Contents                                                     |
| ----------- | ------------------------------------------------------------ |
| `captures/` | RAW readings and separately processed `.txt` transcripts    |
| `config/`   | JSON files with your saved settings/profiles                 |
| `logs/`     | Application logs (one file per session)                      |
| `tessdata/` | Tesseract language models you downloaded from inside the app |

You can delete any of these folders at any time. CaptiOCR will recreate
them on the next run.

Reprocessing writes a new transcript alongside the selected RAW file, which
can be outside the data folder. Local comparison reports aggregate counts.

The opt-in `--validate-synthetic` diagnostic writes synthetic images, raw and
processed text, and a report into the new directory you specify. Its `--screen`
option captures the inside of its own test window; any other window overlapping
that rectangle will also appear. It does not read saved user transcripts.
Delete the diagnostic output when it is no longer needed.

## What CaptiOCR sends over the network

CaptiOCR contacts the network in three situations only:

1. **Update check** on startup against the GitHub Releases API for this
   repository. No personal data is sent.
2. **Tesseract installer download** from the official upstream GitHub
   release URL, only when you accept the in-app prompt to install
   Tesseract. The macOS DMG bundles Tesseract. A source installation can optionally
   use Homebrew, which contacts its own package registries and download hosts.
3. **Language model download** from the official upstream
   `tessdata` GitHub repository, only when you accept to download a
   language from inside the app.

Application-managed downloads use trusted HTTPS endpoints. Homebrew's network
activity is managed by Homebrew, not CaptiOCR's download allow-list.

## What CaptiOCR does **not** do

* It does not record keystrokes, mouse movements, or windows other than
  the region you select.
* It does not collect telemetry or analytics.
* It does not upload captures, screenshots, or logs anywhere.

## Retention

CaptiOCR does not delete captures or logs automatically. You are in full
control of how long they live on disk.

## Contact

See `SECURITY.md` for how to report a privacy or security issue.
