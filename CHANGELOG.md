# Changelog

All notable changes to the **ReelForge AI** project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.2.0] - 2026-12-29

### Offline Reliability, Verified Model Import, Explainable Theme Editing & Security Hardening

This release hardens ReelForge AI for reliable offline desktop operation, adds verified offline model import (including optional local ONNX vision models via OpenCV DNN), makes theme editing transparent and reviewable, tightens training provenance and evaluation reporting, and strengthens IPC, path, storage, and installer safety.

#### Added & Enhanced
* **Offline Reliability & Service Lifecycle**:
  * Removed background auto-update polling (`update-electron-app`); update checks are strictly manual and local installers are discovered offline.
  * Added bounded processing-service startup retries (up to 3 attempts on port-conflict/early-exit races), `NO_PROXY=127.0.0.1,localhost`, per-endpoint request timeouts (`10s` / `30s` / `180s`), `AbortSignal` support, and guarded JSON parsing.
  * Upgraded Windows shutdown and FFmpeg cancellation/timeout to terminate the full process tree (`taskkill /F /T /PID`).
  * Added log rotation (5 MB cap) and restricted `shell.openExternal` strictly to `https:` with renderer permission requests denied.
* **Verified Offline Model Import & Optional Local Vision Model**:
  * Added offline pacing checkpoint import (`.json` + optional/sidecar SHA-256 verification, 10 MB cap, feature/schema validation) staging imports as candidates subject to the promotion gate.
  * Added optional local ONNX image-classification package support (`cv2.dnn`, CPU only: `manifest.json` + `.onnx` + `labels.json`) with required SHA-256 digest verification, directory containment, size caps, and bounded frame/time inference budgets. Zero runtime downloads.
* **Explainable Theme Editing & Review Controls**:
  * Editing brief parser emits a versioned plan (`plan_schema_version: 1`) with `selection_basis`, `subject_query`, `caption_intent`, and `transition_intent`.
  * Editor displays an **Explainable plan summary** panel stating whether selection used **Technical heuristics only** or an active **Local semantic model + heuristics**, plus semantic confidence badges, surfaced analysis warnings, and undoable per-clip **Approve** / **Flag** review buttons.
* **Training Data Integrity & Evaluation Limits**:
  * Shared single-source-of-truth pacing feature extractor (`log_target_duration`, `log_clip_count`) across training, manifest metadata, and inference.
  * Server-side attribution (`_training_source: "user_feedback"`, `actor: "local_user"`, `label_schema_version: 2`) on explicit pacing ratings only; dataset manifest reports quarantined legacy, excluded synthetic/reel, and malformed counts.
  * Training reports 95% Wilson confidence intervals, class balance ratio, repeated-holdout balanced accuracy, recommended sample count (30), and small-dataset warnings.
* **Security, Storage Recovery & Renderer Fixes**:
  * Strict IPC path validation (`openFolderInShell` allows directories only), `installLocalRelease` folder allowlist + symlink/SHA-256/Authenticode checks, and `installRelease` HTTPS/redirect/1 GB cap/SHA-256/Authenticode verification.
  * Atomic `storage_settings.json` writes with `.corrupt` backup, absolute/writable/non-system directory validation, SQLite `PRAGMA integrity_check` with automatic backup on corruption, and interrupted `RenderJob` recovery on restart.
  * Fixed `.cube` LUT validation/containment and return value, validated all `xfade` transitions (`crossfade`, `wipeleft`, `wiperight`, `slideup`, `slidedown`, `dissolve`), honored `bgm.loop`, mapped `ducking_attenuation_db` to `sidechaincompress` ratio, added disk-space checks before media import, and capped batch reference imports (1000) and queued jobs (20).
* **Fixes**:
  * Fixed TypeScript error in `EditorPage.tsx`, formatting drift, and 3 stale/failing Python tests (now **111 passing** tests).

---

## [1.1.0] - 2026-11-14

### Custom 3D LUT Import, Animated Captions, Multi-Track Audio Ducking & Transitions

This release introduces creative color grading via custom 3D LUT import (`.cube`), professional animated caption styles and kinetic presets, intelligent multi-track audio mixing with speech auto-ducking, expanded transition options, and a completely streamlined consumer-focused Updates experience.

#### Added & Enhanced
* **Custom 3D LUT Color Grading (`.cube`)**:
  * Added complete parser, validator, and importer for industry-standard `.cube` 3D Look-Up Tables.
  * Seeded 4 built-in cinematic LUT presets (`Teal_and_Orange.cube`, `Warm_Golden.cube`, `Moody_Film_Noir.cube`, `Clean_Vivid.cube`) automatically into local storage.
  * Direct file picker dialog for importing custom LUT files with instant timeline integration.
  * 1-click **"Apply LUT to all"** clips in the active timeline.
  * Hardware-accelerated rendering using FFmpeg `lut3d` filter.
* **Advanced Caption Styles & Animated Presets**:
  * 5 styled caption presets: `Reel / TikTok Bold (Yellow)`, `Minimalist Modern (White)`, `Cinematic Film (Box)`, `Neon Glow (Cyan)`, and `Classic Default`.
  * 4 dynamic animation presets: `Pop-in / Zoom`, `Slide Up`, `Smooth Fade`, and `None (Static)` driven by FFmpeg `drawtext` kinetic expressions (alpha ramp curves and trigonometric position offsets).
  * Configurable font sizing with automatic scaling relative to target export frame height.
  * Styled preset badges in the timeline caption manager.
* **Multi-Track Audio Mixing & Auto-Ducking**:
  * Dedicated Background Music (BGM) track with audio file picker (`.mp3`, `.wav`, `.m4a`), volume control slider (-30 dB to +6 dB), and loop-to-video-duration toggle.
  * Smart speech auto-ducking: automatically compresses and ducks BGM level during spoken intervals or voiceover using FFmpeg `sidechaincompress` filter with configurable attenuation (-24 dB to -3 dB).
  * Dedicated Voiceover / Narration track with volume slider (-20 dB to +12 dB) and customizable start delay offset.
* **Expanded Clip Transitions**:
  * Added Wipe Left, Wipe Right, Slide Up, Slide Down, and Dissolve transitions alongside Cut, Fade, and Crossfade with adjustable duration (0.1s to 2.0s), powered by FFmpeg `xfade`.
* **Streamlined Consumer Updates & Rollback Interface**:
  * Rebuilt the Updates interface to match clean consumer design standards: completely eliminated technical git repository links, commit hashes, and internal deployment architecture panels.
  * Displays current version with status badge, 1-click update check, and a clean "Version History & Rollback" table.
  * Dedicated crimson **`[Roll Back to This]`** buttons for instant 1-click rollback to previous releases.

---

## [1.0.0] - 2026-11-13

### Initial Production Release Baseline

This release establishes the official `v1.0.0` production baseline of ReelForge AI — a fully integrated, offline-first desktop video editor with reference-video style learning, original-pixel non-generative editing, and self-contained local ML intelligence.

#### Improved & Enhanced
* **Simplified Folder Navigation**: Redesigned storage settings with an intuitive 4-card directory architecture (Media Storage, Exports, Reference Reels, Training Reels) equipped with capacity meters and 1-click **"Open in Explorer"** shortcuts.
* **Video Import & Native Drag-and-Drop**: Separated Windows file selection and folder picker dialogs to prevent directory collisions. Added native OS drag-and-drop support across all studio workspaces (Media Library, Reference Library, Training Studio, Editor).
* **Pacing Preference Training Engine**: Staged training reels are automatically analyzed for duration and shot cadence via `/training/dataset/from-reels`. Added 1-click dataset seed generation (`/training/dataset/seed`) and self-healing training execution (`preparing_dataset` → `training_model` → `evaluating_candidate` → `complete`).
* **Consumer-Focused Updates & Rollback**: Cleaned the Updates UI by eliminating technical repository architecture noise. Added 1-click online rollback to previous versions and local build discovery for offline re-installation and rollback.
* **Release Artifacts**: Built standalone Windows setup package (`ReelForge AI-1.0.0 Setup.exe`) preserved locally in `releases/`.

---

## [0.3.0] - 2026-11-13

### Training Studio Pipeline & Storage Navigation

#### Improved & Enhanced
* **Video Dialog Separation**: Split `dialog.showOpenDialog` into distinct `openFile` and `openDirectory` IPC handlers to resolve Windows Electron directory lockup.
* **Training Dataset Cadence Analysis**: Added `/training/dataset/from-reels` to extract tempo and shot pacing metrics from staged MP4 reels in `storage/training_reels`.
* **Dataset Bootstrapping**: Added `/training/dataset/seed` to seed balanced pacing samples so initial training runs complete without requiring manual feedback ratings.
* **Batch Reference Import**: Added recursive directory import for reference reels (`/reference/import-batch`).
* **Direct Explorer Navigation**: Added `revealInShell` (`shell.showItemInFolder`) to jump directly to assets in Windows Explorer.

---

## [0.2.2] - 2026-10-30

### Color Grading Presets, Audio Controls & Expanded Export Settings

#### Improved & Enhanced
* **Creative Color Grading Presets**: Added 6 creative color grading presets (Neutral, Golden Hour, Cinematic Teal, Vivid Pop, Vintage Film, Dramatic B&W) with 1-click "Grade to all" application across timeline clips.
* **Audio Gain, Mute & Fades**: Added per-clip audio volume sliders (-24 dB to +12 dB), instant mute toggle, and configurable audio fade-in/fade-out durations (0 to 2.0s) mapped directly to FFmpeg `volume` and `afade` filter graphs.
* **Expanded Export Presets**: Added five social-media ready aspect ratios: 9:16 Vertical HD (1080×1920), 9:16 Vertical Fast (720×1280), 4:5 Portrait Feed (1080×1350), 16:9 Landscape HD (1920×1080), and 1:1 Square Feed (1080×1080) with selectable framerates (24, 30, 60 fps) and CRF quality.
* **Release Management Architecture**: Configured standalone public release repository (`yynvr1408/reelforge-ai-releases`) with Squirrel installer publishing.

---

## [0.2.1] - 2026-10-29

### CI/CD Pipeline & Windows Packaging Hardening

#### Improved & Enhanced
* **Electron Forge Build Hardening**: Configured Node 22 CI runtime, disabled temp directory conflicts (`tmpdir: false`), and enabled local Electron runtime cache for offline packaging.
* **Post-Render Quality Verification**: Added FFmpeg post-render scan detecting sustained black intervals and audio clipping near 0 dBFS.
* **In-Session Timeline Undo/Redo**: Added up to 50-step undo/redo stack covering clip trims, speed, reordering, and color modifications.

---

## [0.2.0] - 2026-10-28

### Audio Intelligence, LLM Adapters & In-App Updates

#### Added
* **Musical Beat Snapping**: Bounded autocorrelation tempo hypothesis and cut alignment to musical beat markers.
* **Dialogue Auto-Captions**: Rule-based subtitle generation aligned to dialogue audio segments.
* **In-App Updates Tab**: Added dedicated Updates page checking GitHub releases.
* **LLM Adapters (Phase 6)**: Offline structured prompt adapters for local timeline planning.
* **Storage Cache Purge**: Direct cache cleanup action in Settings.
