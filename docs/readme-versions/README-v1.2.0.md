# ReelForge AI — Version 1.2.0

[![Release](https://img.shields.io/badge/release-v1.2.0-orange.svg)](../../CHANGELOG.md)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-blue.svg)](../../releases/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](../../LICENSE)
[![Architecture](https://img.shields.io/badge/architecture-Offline--First%20%7C%20Non--Generative-brightgreen.svg)](../../FEATURES.md)

**ReelForge AI v1.2.0** hardens offline reliability, adds verified offline model import and optional local ONNX vision model support, makes theme editing explainable and reviewable, tightens training data provenance and evaluation reporting, and strengthens IPC, storage, renderer, and installer security.

---

## v1.2.0 Release Highlights

* **Offline Reliability & Lifecycle**: Zero background update polling (removed `update-electron-app`), bounded service startup retries, `NO_PROXY=127.0.0.1,localhost`, per-endpoint request timeouts, log rotation, and Windows process-tree shutdown/cancellation.
* **Verified Offline Model Import**: Import local pacing checkpoints (`.json` + SHA-256) or optional local ONNX vision classification packages (`cv2.dnn`, CPU only: `manifest.json`, `.onnx`, `labels.json`) with integrity and compatibility checks. Zero runtime downloads.
* **Explainable Theme Editing**: Versioned plan summary clearly shows `Technical heuristics only` vs `Local semantic model + heuristics`, semantic match confidence scores, analysis warnings, and undoable per-clip **Approve** / **Flag** review controls.
* **Training Data Integrity**: Single shared pacing feature extractor (`log_target_duration`, `log_clip_count`), server-side rating provenance, quarantine/exclusion counts, 95% Wilson confidence intervals, repeated-holdout balanced accuracy, and small-dataset warnings.
* **Security & Recovery**: Strict IPC path checks, installer allowlist + SHA-256 & Windows Authenticode verification (`HashMismatch` / `NotTrusted` blocked), atomic storage config with `.corrupt` backup, SQLite `PRAGMA integrity_check`, interrupted `RenderJob` recovery, LUT containment/validation, full `xfade` validation, `bgm.loop` & ducking attenuation fixes, disk-space checks, and job/batch limits.

For full feature details, see [FEATURES.md](../../FEATURES.md).  
For the latest version history and release notes, see [CHANGELOG.md](../../CHANGELOG.md).

---

## Included Artifacts
- **Windows Squirrel Installer**: `releases/ReelForge AI-1.2.0 Setup.exe`
- **Previous Installer (Rollback)**: `releases/ReelForge AI-1.1.0 Setup.exe`
- **Release Manifest**: `releases/README.md`
