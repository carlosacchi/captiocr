# 🖥️ CaptiOCR - Real-Time Screen Text Extraction

[![GitHub Release](https://img.shields.io/github/v/release/CarloSacchi/CaptiOCR)](https://github.com/CarloSacchi/CaptiOCR/releases/latest)
[![CodeQL](https://github.com/carlosacchi/captiocr/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/carlosacchi/captiocr/actions/workflows/github-code-scanning/codeql)

**CaptiOCR** turns visible captions from Teams, Zoom, Meet and other applications into local UTF-8 text files.
It reads a region of your display using Tesseract. It does not record audio or join your meeting.
Enable captions in your meeting application first and check your organization's transcription rules.

**Windows downloads** are available as a portable executable and an MSI on the
[release page](https://github.com/CarloSacchi/CaptiOCR/releases/latest).
See [macOS support](#-macos-support) for Apple Silicon builds.
This guide describes the Windows source in this branch. Check the release notes for features in your installed build.

## Key features on Windows

- Select a region across connected displays, drag the timer or border to move it, or use **Redraw** to resize it.
- **Pause** and **Resume** keep the same session and text file. The timer shows active capture time.
- Choose English, Italian, French, Spanish, German or Portuguese. Save settings as named profiles.
- Follow the latest caption and OCR confidence, then reprocess the RAW file with different settings.
- OCR and text processing stay local. See [Privacy](PRIVACY.md) and [Security](SECURITY.md).

---

## 🛠️ Prerequisites

Before installation, ensure you have:
- ✅ **Python 3.9+** installed  
- ✅ **Tesseract OCR** installed ([Download here](https://github.com/tesseract-ocr/tesseract))  
- ✅ **Windows OS** (primary support)  

---

## 🍎 macOS Support

Download the Apple Silicon DMG from the [release list](https://github.com/CarloSacchi/CaptiOCR/releases).
Look for a tag starting with `macos-v`. The [macOS source](https://github.com/CarloSacchi/CaptiOCR/tree/macos)
uses its own build and update channel. Capture is limited to the primary display.
Screen Recording permission is required. The Windows controls below are specific to this branch.

---

## 📦 Installation

### **1️⃣ Clone the Repository**
```bash
git clone https://github.com/CarloSacchi/CaptiOCR.git
cd CaptiOCR
```

### **2️⃣ Install Python Dependencies**
```bash
python -m pip install -r requirements.txt
```

### **3️⃣ Install Tesseract OCR**

**Windows users:**  
Download and install Tesseract from the [official releases](https://github.com/tesseract-ocr/tesseract/releases).  
The application will automatically detect standard installation paths.

---

## Quick start on Windows

1. Launch CaptiOCR or run `python CaptiOCR.py` from the source directory.
2. Select the language shown on screen. **Captions** uses automatic page segmentation
   (`--psm 3`). **Document** assumes a uniform text block (`--psm 6`). Both modes use the same local OCR engine.
3. Choose **Start capture**, draw a rectangle at least 70 × 70 pixels and press **Enter**.
   **Esc** or right-click cancels. Avoid gaps between displays.
4. Drag the timer or the outer border to move the rectangle. Clicks in the center reach the app underneath.
   Choose **Locate** in the main window to reveal the controls and highlight the outline for 2.4 seconds.
   Locate works while paused and keeps the selected area. Choose **Redraw** to select another area.
   OCR pauses while moving or selecting. **Enter** applies the selection and **Esc** restores the previous one.
   A manual pause stays active across Redraw. When no toolbar fits outside the selection, use the main window.
5. Choose **Stop** or press **Ctrl+Q**. Wait for ongoing work to finish.
   Enter a filename prefix or leave it blank to process. **Cancel** retains the RAW file only.
   Use **Open captures** to find both files. Ctrl+Q also starts selection when idle.
   If the global shortcut is unavailable, Ctrl+Q works while CaptiOCR has focus.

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

Pillow ImageGrab uses the Windows virtual desktop. The rectangle is already in physical screen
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

The default Windows data directory is `%LOCALAPPDATA%\CaptiOCR`.
Existing nonempty folders beside the application take precedence for compatibility.

| Folder      | Contents                                                     |
| ----------- | ------------------------------------------------------------ |
| `captures/` | Timestamped RAW and processed text files      |
| `config/`   | JSON files with saved settings/profiles                      |
| `logs/`     | One log file per session                                     |
| `tessdata/` | Tesseract language models you downloaded from inside the app |

- **Windows:** `%LOCALAPPDATA%\CaptiOCR\`
- **Other OSes:** `~/.captiocr/`
- **Override:** set the `CAPTIOCR_USER_DATA` environment variable to relocate everything (legacy in-tree folders are still detected as a fallback).

---

## 🔧 Configuration

Use **File → Save Settings** and **Load Settings** for named JSON profiles.
CaptiOCR also saves the last configuration on exit. Profiles remember the selected language,
mode, capture timing and post-processing settings. Select the capture area at each start.

---

## Security hardening

### Application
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
- Build attestations are optional. See the release assets for checksums and available verification material.

Full threat model and reporting process: [SECURITY.md](SECURITY.md).

---

## 📋 System Requirements

- **OS**: Windows 10/11 (primary); macOS (Apple Silicon, separate release line — see [macOS Support](#-macos-support)); Linux (experimental)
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

### Planned improvements

- Preview the selected region before starting and warn about long periods without recognized text.
- Offer per-application profiles, plain TXT without timestamps, SRT and WebVTT with estimated timings.
- Recover interrupted sessions and support batch reprocessing.
- Add a dark theme and optional corner handles for small area adjustments.
- Share the text engine, session state and settings between Windows and macOS. Isolate screen acquisition,
  monitor coordinates, permissions and shortcuts in platform modules. Keep separate packaging jobs.
- Validate macOS multi-display capture and migrate existing update clients before combining releases.

### Stable release checklist

- Compare synthetic and anonymized captures for negations, figures, speaker changes and repeated passages.
- Verify upgrades from saved profiles, cancellation, pause, redraw, stop during OCR and recovery from errors.
- Test Windows display scale combinations, negative origins, edge placement and monitor disconnection.
- Verify the portable and installed builds on clean systems, update detection, checksums and release notes.

---

## 🤝 Contributing

We welcome contributions! Here's how to get started:

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/amazing-feature`)
3. **Follow** the development guidelines below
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