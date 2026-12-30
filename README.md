# 🖥️ CaptiOCR - Real-Time Screen Text Extraction

[![GitHub Release](https://img.shields.io/github/v/release/CarloSacchi/CaptiOCR)](https://github.com/CarloSacchi/CaptiOCR/releases/latest)
[![CodeQL](https://github.com/carlosacchi/captiocr/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/carlosacchi/captiocr/actions/workflows/github-code-scanning/codeql)

**CaptiOCR** transcribes visible captions from applications like **Microsoft Teams**, **Zoom**, and **Google Meet**. Select a rectangle on screen to run **Tesseract OCR** locally, save RAW readings and reconstruct a continuous transcript from overlapping captions.

> 🔒 **Security & privacy**: CaptiOCR runs entirely on your machine and does
> not transmit captures, screenshots, or logs to any server. It registers a
> global `Ctrl+Q` hotkey on Windows; on macOS this shortcut works only
> while CaptiOCR has focus. User data lives under `%LOCALAPPDATA%\CaptiOCR`
> on Windows or `~/Library/Application Support/CaptiOCR` on macOS (overridable via
> `CAPTIOCR_USER_DATA`). Network access is limited to a hard-coded HTTPS
> allow-list (GitHub Releases for updates, the upstream Tesseract installer,
> and the official `tessdata` repository). See [SECURITY.md](SECURITY.md)
> and [PRIVACY.md](PRIVACY.md) for the full disclosure and how to verify
> released artifacts (SHA256 + GitHub build provenance attestations).

---

## 💼 Why CaptiOCR? (No paid AI add-on required)

If all you actually want is **a written record of what was said in your meeting**, you do not need to pay for an AI add-on, route your meeting audio through a third-party transcription service, or grant a bot recording rights to your call. CaptiOCR turns the **live captions your meeting tool already shows on screen** into a clean, local `.txt` transcript.

That means you can take meeting notes without:

| Platform / tool         | Add-on you'd otherwise need for AI notes                                              | Replaced by CaptiOCR |
| ----------------------- | -------------------------------------------------------------------------------------- | :------------------: |
| Microsoft Teams         | **Microsoft 365 Copilot** license (≈ $30 / user / month, on top of M365)               |          ✅          |
| Google Meet / Workspace | **Gemini for Google Workspace** add-on (paid SKU, "Take notes for me")                |          ✅          |
| Zoom                    | **Zoom AI Companion** (bundled on paid Zoom plans only; not on free tier)             |          ✅          |
| Webex                   | **Webex AI Assistant** (paid add-on)                                                  |          ✅          |
| Cross-platform          | **Otter.ai / Fireflies / Fathom / Read.ai** subscriptions and meeting-bot recorders   |          ✅          |

What you trade for that:

- ✅ **Zero subscription** — CaptiOCR is MIT-licensed and free.
- ✅ **No bot in your meeting** — nothing joins the call, no recording-consent banner is triggered, no third-party participant appears in the attendee list.
- ✅ **No audio leaves your machine** — CaptiOCR never touches the microphone or system audio. It reads the *pixels* of the captions region your meeting tool is already rendering, OCRs them locally, and writes text to disk.
- ✅ **No cloud account, no sign-in, no telemetry.** See [PRIVACY.md](PRIVACY.md).
- ⚠️ **Requirement:** the meeting platform must be showing live captions on screen (Teams, Meet, Zoom, Webex, YouTube live captions, etc. all support this — usually a one-click toggle). CaptiOCR transcribes what is *visible*; it does not generate captions from audio.

> Disclaimer: third-party product names and pricing tiers above are referenced for comparison only and may change. Always check your meeting platform's terms of service and your organization's policies regarding recording or transcribing meetings before using any tool, including CaptiOCR.

---

## ✨ Key Features

✅ **Real-time OCR processing** using [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) — fully local, no network round-trips for recognition  
✅ **Progressive caption reconstruction** with corrections, recurring speaker labels and uncertain line markers
✅ **Multi-language support** (English, Italian, French, German, Portuguese) with on-demand `traineddata` downloads from a trusted allow-list  
✅ **Display detection** with Windows DPI awareness and native macOS Retina scaling
✅ **Dynamic area selection** — drag, resize, and move the capture region during operation  
✅ **Profile management** — save and load different configurations per application  
✅ **Hotkey support** — `Ctrl+Q` is global on Windows and in-app on macOS
✅ **Export options** — save captured text with custom naming  
✅ **Automatic update check** on startup against the GitHub Releases API (no personal data sent)  
✅ **Reprocess utility** — re-run the post-processing pipeline against any raw capture file via [scripts/reprocess_capture.py](scripts/reprocess_capture.py)  
✅ **Signed Windows builds** with `SHA256SUMS.txt` and GitHub build-provenance attestations  
✅ **Per-user data folder** under `%LOCALAPPDATA%\CaptiOCR` — nothing is written next to the binary  
✅ **Modular architecture** — clean, maintainable codebase  

---

## 🛠️ Prerequisites

When running from source, ensure you have:
- ✅ **Python 3.11** (macOS build and test environment)
- ✅ **Tesseract OCR** installed ([Download here](https://github.com/tesseract-ocr/tesseract))  
- ✅ **Windows**, or **macOS on Apple Silicon**

---

## macOS 0.24.2

The macOS package is `CaptiOCR-v0.24.2-macos-arm64.dmg` (release tag `macos-v0.24.2`).
The app bundles Python and Tesseract; Homebrew is not required for the DMG.
Move the app to Applications before granting Screen Recording permission.

- AppKit detects connected displays in points. Keep the rectangle on visible
  screens. Secondary displays and mixed-scale layouts are experimental on macOS.
- Enable the app under **System Settings > Privacy & Security > Screen & System
  Audio Recording**, then restart it. macOS can also show a separate screen-access
  confirmation; dismiss/allow it before capturing captions.
- Native Retina pixels are preserved. Three consecutive frame failures stop the session
  with an explicit error instead of being mistaken for empty text.
- Stop and Close wait asynchronously for the worker. Screenshot operations have
  a 5-second timeout and OCR a 10-second timeout; another session cannot start
  while the previous worker is still stopping.
- Existing interval settings are preserved. Every frame is paced, including
  empty/artifact frames. The interval targets time between frame starts; when OCR
  takes longer, frames do not overlap. Try 1–2 seconds in interval settings for
  short-lived captions, measuring CPU load and transcript completeness.
- Update checks select stable `macos-v*` releases with DMG assets, not the
  repository-wide latest Windows release. macOS publishes to the public `macos`
  branch, independently of Windows `main`.

### Synthetic validation

These commands create a **new** output directory containing expected/acquired
images, OCR inputs, raw text, processed text, and a JSON pass/fail report.
They use isolated app data and never read your saved transcripts.

```bash
python -m unittest discover -s tests -v
python -m captiocr.diagnostics /tmp/captiocr-synthetic
/Applications/CaptiOCR.app/Contents/MacOS/CaptiOCR \
  --validate-synthetic /tmp/captiocr-screen-test --screen
```

The default diagnostic tests generated images with real Tesseract and
post-processing. `--screen` additionally captures the inside of its own synthetic
caption window, with the capture overlay present. Keep that window unobstructed;
permission prompts or other windows covering it correctly cause a failed test.
Success requires exact recognized words, unchanged image dimensions, and no
missing expected words in the processed transcript.

### Release procedure

1. Update `version.txt` and `RELEASE_NOTES.txt` on `feature/osx`.
2. Run regression tests and validate the packaged app on the supported macOS.
3. Commit and push the branch; branch CI creates a DMG artifact without a release.
4. Create and push the matching annotated `macos-vX.Y.Z` tag.
5. Tag CI builds and tests the app, publishes the private release, then explicitly
   calls the public macOS publisher. Both releases retain the same notes/assets.
   `GITHUB_TOKEN` release events alone do not chain workflows.

The public publisher checks out the exact release tag. Signing and notarization
still depend on the configured Apple credentials; ad-hoc signing is not Apple
notarization. macOS is not marked as the repository-wide latest release.

---

## 📦 Installation

### **1️⃣ Clone the Repository**
```bash
git clone https://github.com/CarloSacchi/CaptiOCR.git
cd CaptiOCR
```

### **2️⃣ Install Python Dependencies**
```bash
pip install -r requirements.txt
```

### **3️⃣ Install Tesseract OCR**

**Windows users:**  
Download and install Tesseract from the [official releases](https://github.com/tesseract-ocr/tesseract/releases).  
The application will automatically detect standard installation paths.

---

## 🚀 Quick Start

Run the application:
```bash
python CaptiOCR.py
```

## Quick start on macOS and Windows

1. Launch CaptiOCR or run `python CaptiOCR.py` from the source directory.
2. Select the language shown on screen. **Captions** uses automatic page segmentation
   (`--psm 3`). **Document** assumes a uniform text block (`--psm 6`). Both modes use the same local OCR engine.
3. Choose **Start capture**, draw a rectangle at least 70 × 70 pixels and press **Enter**.
   **Esc** or right-click cancels. On macOS you can also double-click or press **Confirm**.
   Avoid gaps between displays.
4. Drag the timer or the outer border to move the rectangle. Clicks in the center reach the app underneath.
   Choose **Locate** in the main window to reveal the controls and highlight the outline for 2.4 seconds.
   Locate works while paused and keeps the selected area. Choose **Redraw** to select another area.
   OCR pauses while moving or selecting. **Enter** applies the selection and **Esc** restores the previous one.
   A manual pause stays active across Redraw. When no toolbar fits outside the selection, use the main window.
5. Choose **Stop** or press **Ctrl+Q**. Wait for ongoing work to finish.
   Enter a filename prefix or leave it blank to process. **Cancel** retains the RAW file only.
   Use **Open captures** to find both files. Ctrl+Q also starts selection when idle.
   On macOS, Ctrl+Q requires focus. On Windows the shortcut is global when available.

### Capture transparency

Choose **Settings → Capture transparency** before or during a capture. The toolbar and outline
start at 90% transparency. Select 75%, 50%, or 25% for more contrast, or 0% for opaque controls.
The change takes effect immediately, including while paused, and is saved with your settings.
Enable **Reveal toolbar on hover** in the same menu to make the toolbar opaque while the pointer
is over it. This option starts off and is saved with each profile. Redraw keeps the selected level. The caption area stays clear and the selection screen is unchanged.
The controls can still appear in a shared screen or recording.

### Timing and confidence

**Settings → Configure Capture Interval** controls the minimum, maximum and number of unchanged
readings before slowing down. Defaults are 3 and 6 seconds. A new caption resets the interval.
An OCR operation can take longer than the configured interval. Empty readings also respect the timer.

**Check pixels before OCR** is experimental and off by default. It compares all selected pixels at
the minimum interval. Identical images skip OCR up to the maximum interval. Every pixel change
triggers OCR at the next check. A shorter minimum can help with fast captions but increases workload.

The OCR score is Tesseract's rounded average word confidence for the latest reading, on a scale of 0 to 100.
For example, scores of 95, 5 and 80 give a displayed value of 60. All three words are saved.
A dash indicates no score. This value cannot verify meaning or estimate accuracy across a meeting.
Use high contrast, enlarge small captions and keep controls outside the capture area.

### From screenshot to transcript

On macOS, `screencapture` takes the selected rectangle in points and preserves native pixels.
Its temporary PNG is deleted after loading. Windows uses Pillow ImageGrab with physical screen
coordinates, including negative origins. CaptiOCR passes only the selected crop to Tesseract.

- **RAW** contains timestamped OCR readings, with normalized whitespace and control characters removed.
  Adjacent identical readings and complete selection instructions are skipped. A timestamp without text
  separates segments. Metadata records the capture settings, area changes, OCR version and final counters.
- **Processed** text joins ordered overlapping captions. Internal corrections are retained with context,
  even when a new suffix follows. Conflicting readings can both appear. Speaker labels keep their spelling.
  Short answers, signs and numbers have no minimum score. A word change can be an OCR error.
  An open sentence can continue across a correction to an earlier line. In Captions mode, repeated
  Teams-style speaker headings can start separate turns. Brackets indicate inferred labels. Check
  attribution against RAW. A leading `[?]` marks a possible clipped line whose words have been kept.
  Document mode skips this layout detection.
- **Settings → Configure Post-Processing** controls overlap length and the frequency and voting windows
  for isolated border noise. The legacy minimum sentence length now controls overlap. Words never have
  to meet a frequency threshold. Old similarity fields in profiles no longer filter live readings.
- Review critical wording against RAW. Brief captions can disappear between samples and OCR can misread
  visible text. The processed file favors retaining uncertain readings, which can leave repeated passages.

### Reprocess a capture

Use **File → Reprocess Capture** while idle. Choose **Yes** for the current profile or **No** for
the recorded processing options. Missing options in older captures use built-in defaults.
Reprocessing always uses the installed algorithm. It cannot restore text missing from RAW.

From the source directory, the following command uses recorded options.

```bash
python scripts/reprocess_capture.py path/to/raw.txt optional_output_name
```

The new file is saved next to RAW, with a numeric suffix if needed. No existing transcript is overwritten.

### Compare transcripts locally

Run the following command on two versions of the same capture. It prints aggregate counts only.

```bash
python scripts/compare_capture.py raw.txt earlier_processed.txt newer_processed.txt
```

The repeat metric counts normalized words in matching runs of eight or more words in another,
earlier row within 30 seconds. Speaker turns and punctuation can affect these results. The tool
also checks the presence of distinct number forms and three-word sequences around selected English
and Italian negations or numbers. Matches can span lines. Counts help locate regressions but cannot
verify what was said or distinguish every intentional repetition.

---

### Profile Management
- **Save Settings** — store optimized configurations
- **Quick Load** — switch between saved profiles
- **Application-specific** — different settings for Teams, Zoom, Meet

---

## 💡 Tips & Best Practices

### **Optimizing OCR Accuracy**
- **Language Selection**: Choose the correct language model for best results with accents and special characters
- **Capture Area**: Select narrow, wide rectangles focusing on subtitle regions
- **Minimum Size**: Ensure capture areas are at least 70×70 pixels (points on macOS)
- **Stable Areas**: Target regions where text appears consistently

### **Performance Optimization**
- **Close unnecessary applications** to reduce system load
- **Use specific language models** rather than auto-detection
- **Regular cleanup** of old capture files and logs
- **Monitor system resources** during extended capture sessions

---

## 📁 Project Structure

```
CaptiOCR/
├── CaptiOCR.py                 # Main application entry point
├── CaptiOCR.spec               # PyInstaller build spec (UPX disabled for public builds)
├── captiocr/                   # Core application package
│   ├── config/                 # Settings, constants, app info
│   ├── core/                   # OCR engine, capture loop, text processor
│   ├── models/                 # Data models (CaptureConfig, ...)
│   ├── ui/                     # Tkinter UI (main window, dialogs, selection)
│   └── utils/                  # File / language / monitor / logger helpers
├── scripts/
│   └── reprocess_capture.py    # Re-run post-processing on a raw capture file
├── requirements.txt            # Pinned runtime deps
├── requirements.lock           # Hashed lockfile for reproducible installs (CI)
├── SECURITY.md                 # Security policy & artifact verification
├── PRIVACY.md                  # Privacy policy
└── .github/workflows/          # build.yml + security.yml (bandit/pip-audit/ruff)
```

User-writable data is **not** stored next to the binary. It lives under your per-user data folder:

| Folder      | Contents                                                     |
| ----------- | ------------------------------------------------------------ |
| `captures/` | Timestamped `.txt` files with the processed transcript      |
| `config/`   | JSON files with saved settings/profiles                      |
| `logs/`     | One log file per session                                     |
| `tessdata/` | Tesseract language models you downloaded from inside the app |

- **Windows:** `%LOCALAPPDATA%\CaptiOCR\`
- **Other OSes:** `~/.captiocr/`
- **Override:** set the `CAPTIOCR_USER_DATA` environment variable to relocate everything (legacy in-tree folders are still detected as a fallback).

---

## 🔧 Configuration

The application uses JSON configuration files stored under `<user data>/config/`:
- **User preferences** — UI settings, language choices
- **Language data** — available OCR models
- **Capture profiles** — saved area configurations + post-processing parameters (Emit Score Threshold, Frequency Window, Frame Voting Window)

---

## 🔐 Security Hardening (v0.17.2+)

v0.17.2 was a dedicated security release. The hardening is layered and visible — none of it is opt-in:

### Application
- **URL allow-listing** for every network download. The Tesseract installer URL is validated against a pinned host list and requires user confirmation before execution ([captiocr/core/ocr.py](captiocr/core/ocr.py)). `traineddata` downloads are restricted to a language allow-list, the source URL host is validated, and the file is moved into place via an atomic rename ([captiocr/utils/language_manager.py](captiocr/utils/language_manager.py)).
- **Per-user data folder** under `%LOCALAPPDATA%\CaptiOCR` (legacy in-tree fallback + `CAPTIOCR_USER_DATA` override) so captures, logs, settings, and downloaded language files never co-mingle with the installed binary ([captiocr/config/constants.py](captiocr/config/constants.py)).
- **Hotkey disclosure** — the global `Ctrl+Q` hook is disclosed in the About dialog and a Help → Privacy & Security menu item links the policies ([captiocr/ui/main_window.py](captiocr/ui/main_window.py)).
- **No telemetry, no analytics, no remote storage.** See [PRIVACY.md](PRIVACY.md).

### Build & supply chain
- **UPX disabled** for public PyInstaller builds (UPX-packed binaries trip many AV engines and obscure provenance).
- **Hashed lockfile** (`requirements.lock`) with `pip install --require-hashes` in CI for reproducible installs.
- **CI security workflow** ([`.github/workflows/security.yml`](.github/workflows/security.yml)) running `bandit` (static analysis), `pip-audit` (dependency CVEs), and `ruff` on every PR and weekly. High-severity findings fail the PR.
- **`SHA256SUMS.txt`** generated for every release artifact.
- **GitHub build-provenance attestations** (`actions/attest-build-provenance`) for the `.exe` and `.msi` so users can cryptographically verify that a download was built by the official workflow:

  ```bash
  gh attestation verify CaptiOCR-vX.Y.Z-portable.exe --owner CarloSacchi
  ```

Full threat model and reporting process: [SECURITY.md](SECURITY.md).

---

## 📋 System Requirements

- **OS**: Windows 10/11; macOS on Apple Silicon; Linux experimental
- **RAM**: 4GB minimum, 8GB recommended
- **CPU**: Multi-core processor recommended for real-time processing
- **Display**: Support for multiple monitors with varying DPI
- **Storage**: 100MB+ for application and language files

---

## 🐛 Troubleshooting

### **Common Issues:**
- **OCR not working**: Verify Tesseract installation and PATH
- **Text not detected**: Check language selection and capture area size
- **Performance issues**: Close other applications, check system resources
- **Multi-monitor problems**: Update display drivers, check DPI settings

### **Debug Logging:**
Enable debug logging in the application settings to capture detailed operation information for troubleshooting.

---

## 🗺️ Roadmap

### **Upcoming Features**
- 🔄 **Live translation** integration
- 🔄 **Cloud storage** synchronization  
- 🔄 **Export formats** (PDF, HTML, Word)
- 🔄 **API integration** for external applications
- 🔄 **Dark mode** and theme customization
- 🔄 **Batch processing** capabilities

---

## 🤝 Contributing

We welcome contributions! Here's how to get started:

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/amazing-feature`)
3. **Follow** the coding guidelines in `CLAUDE.md`
4. **Commit** your changes (`git commit -m 'Add amazing feature'`)
5. **Push** to the branch (`git push origin feature/amazing-feature`)
6. **Open** a Pull Request

### **Development Guidelines**
- Follow **PEP 8** Python style guide
- Use **type hints** and **docstrings**
- Maintain **modular architecture**
- Add **comprehensive logging**
- Update **version numbers** for functional changes

---

## 📄 License

This project is licensed under the **MIT License** - see the [LICENSE](LICENSE) file for details.

---

## 👤 Author & Support

**Author:** Carlo Sacchi
**Website:** [https://www.captiocr.com](https://www.captiocr.com)

For support, feature requests, or bug reports, please open an issue on GitHub.

---

**⭐ If CaptiOCR helps you, please consider giving it a star on GitHub!**