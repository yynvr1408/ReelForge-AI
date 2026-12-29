# ReelForge AI offline and theme editing audit

## Summary

The core app already has a local Electron shell, Python processing service, SQLite store, FFmpeg renderer, and CPU pacing model. It could import, plan, render, and train without internet, but its runtime and docs did not consistently honor that design. Theme instructions had no real theme parser, and the training workflow could manufacture preference labels from video duration or seed values.

This pass makes the default workflow local, adds bounded built-in theme recipes, and makes pacing training consume explicit ratings only. It does not add semantic video understanding.

## Findings and changes

| Priority | Finding | Change |
| --- | --- | --- |
| High | GitHub update checks ran automatically from the app process and when the Updates page opened. | Removed startup polling and page-open checks. Checking online is a manual action; local installer discovery remains available offline. Added network timeouts and HTTPS GitHub release host checks for downloads. |
| High | OpenAI could be selected if an API key happened to be present in the inherited environment. | Cloud parsing now also requires `REELFORGE_ALLOW_CLOUD_LLM=1`. Ollama endpoints are restricted to loopback. |
| High | Reels and seed records were turned into artificial `Too Fast`/`Too Slow` labels, and training auto-generated them when user feedback was low. | Removed auto-generation from training, removed demo dataset actions from the renderer, added provenance to generated examples, and excluded generated or reel-derived examples from manifests/model fitting. Training uses valid explicit timeline ratings only. |
| High | Brief feedback could be saved without a valid duration when duration came from the brief instead of the duration field. | Feedback now records the generated timeline's actual duration and clip count. |
| High | Model training used timeline clip count while inference used imported file count, and could report a model use without applying its adjustment. | Inference now estimates timeline clip count from target duration and shot length, gives explicit brief pacing priority, and applies the active model when there is no direct pacing override. |
| High | Theme words did not affect the edit. The editor only recognized a small set of generic constraints. | Added local recipes for cinematic, travel, food, fitness, product, wedding, party, vlog, luxury, vintage, and wellness themes. Recipes set shot pacing, supported color controls, and available audio/motion ranking cues. |
| Medium | Alternative edit buttons could generate with stale React state and a shot length could be mistaken for total duration. | Alternative selection passes a complete brief directly into generation and uses the shot-length parser. |
| Medium | Local processing requests had no deadline, and shutdown treated “signal sent” as “process exited,” so a wedged service could hang a UI call or survive app quit. | Added a bounded local request timeout and based forced shutdown on actual process exit state. |
| Medium | Training and offline documentation conflicted with implementation and overstated what staged reels teach. | Updated offline, theme, training, feature, architecture, and roadmap docs. |
| Medium | Optional language-model JSON was accepted without checking field types or planner bounds. | Added a bounded response filter before model output reaches timeline planning; local brief constraints remain authoritative. |

## Remaining product gaps

1. **Semantic scene selection is not implemented.** A “food” recipe changes pacing and grade; it cannot find frames containing a dish. Subject-specific editing needs a local vision model, a safe model import/package lifecycle, resource limits, confidence scores, and a review UI. That model must ship with the installer or be imported from disk for strict offline use.
2. **Training is pacing-only.** It learns from explicit duration/clip-count ratings. It does not learn themes, visual style, subject meaning, transitions, or audio mixes. Reliable learning of those tasks needs labeled examples and separate evaluations.
3. **Older feedback may contain synthetic records from previous versions.** Reel-derived records are recognizable by their `source_reel` field and are excluded. All pacing rows without the new `user_feedback` provenance marker are now excluded from training; Settings calls these out so users can re-rate timelines. Old rows are retained and can be deleted manually.
4. **Offline packaging still depends on having build inputs available locally.** A fresh source checkout needs the locked npm/Python dependencies and Python 3.12 plus the packaged Electron runtime. The installed app bundles its processing executable and FFmpeg, but a clean-machine installer and disconnected launch still need verification.
5. **Network access remains possible only by deliberate action/configuration.** Manual online update checks and explicitly enabled OpenAI brief parsing still use the network. If the requirement is zero external calls even when a user opts in, remove those code paths and keep updates limited to local installers.
6. **Other known editing limits remain:** no OCR/object/action recognition, semantic duplicate detection, reliable speech transcription by default, or learned cinematic style model; some audio/shake signals are heuristics. Existing architecture/security, storage-recovery, and Windows installer/update integration gaps remain tracked in `docs/development/known-limitations.md` and `docs/development/implementation-roadmap.md`.
7. **Service lifecycle hardening remains:** a port is selected and released before the service binds, so another process can win the small startup race. Local service requests now time out and shutdown escalation was fixed, but a retry-on-port-conflict path and a clean offline Windows install still need validation.
8. **The pacing dataset is small by design today.** Eight ratings unlock training, but a 4-example holdout is weak evidence. Increase the recommended sample count, report uncertainty, and use repeated stratified evaluation before relying on the model for important edits.
9. **Installer authenticity is not complete.** Online updates now require HTTPS from the configured GitHub release path, but the downloaded installer is not checked against a published digest or Windows signature. Configure signing and verify a signed manifest/checksum before executing release installers.
10. **Packaging cleanup remains:** `update-electron-app` is no longer invoked but remains an npm dependency; remove it from package metadata/lock after confirming no other release tooling depends on it.

## Recommended next steps

1. Keep legacy unmarked feedback excluded and add export/review tools for dataset provenance and future labels.
2. Package/import a small local vision model and add a theme-to-content ranking path with confidence and user correction. Keep a no-model fallback and never download a model at runtime.
3. Extend training only after defining separate labeled tasks (subject relevance, pacing, grade, and audio) and holdout metrics for each.
4. Run the existing processing, TypeScript, lint, and package workflows in a normal Windows environment. Confirm offline launch, import, analysis, render, database persistence, model training, and clean installer install.

## Verification status

Initial audit pass did not run tests, typecheck, lint, packaging, or an offline install.

## Follow-up hardening status (2026-12-29)

A subsequent pass resolved the following remaining items:
- Fixed the `EditorPage.tsx` TypeScript error, formatting drift, and 3 stale/failing Python tests.
- Added bounded startup port-conflict retries, `NO_PROXY=127.0.0.1,localhost`, Windows process-tree shutdown (`taskkill /F /T`), log rotation (> 5 MB), per-endpoint request timeouts, and safe JSON parsing.
- Hardened IPC shell-path validation, `installLocalRelease` allowlist/symlink/SHA-256/Authenticode checks, `installRelease` HTTPS/redirect/size/SHA-256/Authenticode checks, renderer permission denial, and `https:`-only external links.
- Added storage write-probe/atomic persistence/corrupt config backup, SQLite `PRAGMA integrity_check` with corrupt backup, interrupted `RenderJob` recovery, `JobManager` queue cap, LUT containment/validation fixes, full xfade transition validation, disk-space checks before media copy, and `bgm.loop` / `ducking_attenuation_db` renderer fixes.
- Removed unused `update-electron-app` from `apps/desktop/package.json`.
- Added verified offline pacing model import (`.json` + SHA-256) and optional offline-imported local ONNX vision model support (`cv2.dnn`, CPU, `manifest.json` + `.onnx` + `labels.json`, SHA-256 verified, bounded runtime).
- Added versioned explainable theme plans, subject-query extraction, `selection_basis` labeling, per-clip **Approve** / **Flag** review controls, shared pacing feature extraction, dataset quarantine/exclusion counts, 95% Wilson CIs, and repeated-holdout balanced accuracy reporting.
- Reconciled stale claims across `README.md`, `FEATURES.md`, `docs/releases/release-process.md`, `docs/development/known-limitations.md`, `docs/user-guide/offline-operation.md`, `docs/user-guide/video-editing.md`, and `docs/training/training-guide.md`.

Verified in this pass:
- Python tests: `111 passed, 1 warning` in 11.77s.
- TypeScript `tsc --noEmit`: passed (0 errors).
- `oxlint` and `oxfmt --check`: passed (0 warnings, 0 errors, all 39 files formatted).
- Packaging: `npm run make --prefix apps/desktop` succeeded in 2m 19s, producing `b/ReelForge AI-win32-x64/ReelForge AI.exe`, `resources/app.asar`, `resources/rf/reelforge-processing.exe`, bundled FFmpeg/FFprobe, and `b/make/squirrel.windows/x64/ReelForge AI-1.1.0 Setup.exe` (`320,441,856` bytes, SHA-256 `d8df50947ce613005299929c1c8bbb73445caa1463866047255b76d71ef78a66`, Authenticode `NotSigned`).
- Frozen service smoke test: launched `resources/rf/reelforge-processing.exe` directly over loopback with `NO_PROXY=127.0.0.1,localhost` and temp data dir; verified `/health`, `/models`, `/luts`, `/training/dataset/manifest`, `/storage`, 401 auth rejection, and clean `taskkill /F /T` exit with no orphan process.
- Not run in this pass: true air-gapped / clean-VM Windows Squirrel `Setup.exe` installation and manual GUI click-through, and live semantic `.onnx` model inference with a real external model weight file (no pretrained weights are bundled).

## Copy/paste implementation prompt

```text
Work in the ReelForge AI repository. Read README.md, FEATURES.md, AGENTS.md files, architecture docs, known limitations, and the current code before editing. Treat implementation as the source of truth and reconcile stale claims in every user-facing document.

Goal: make the installed editor reliable without internet and make user-provided themes produce honest, reviewable edits. Preserve the Electron + local Python + SQLite + FFmpeg architecture and original-pixel editing constraint.

Offline behavior
- No network request may be required for launch, import, media/reference analysis, project persistence, timeline planning, rendering, or feedback training.
- Do not check for updates at startup or page open. Keep online update checks as a clearly labeled user action, with timeouts, HTTPS, repository allowlists, safe redirects, signed digest verification, and no installer execution until the user starts it. Discover local installers without a network connection.
- Keep the built-in parser local. Restrict optional Ollama to loopback. Keep cloud parsing disabled unless an explicit opt-in and API key are present; clearly disclose that the brief leaves the device. If strict zero-network mode is selected, remove cloud and online updater code paths entirely.
- Ensure the release includes the Python processing service, FFmpeg/FFprobe, fonts, and every runtime asset needed for offline use. Do not silently download packages or models after install. Support offline model import with version, license, architecture, size, SHA-256, and compatibility checks.
- Resolve the free-port startup race with bounded retries or another safe local binding design. Make readiness and failures visible. Add request deadlines and reliable child-process shutdown/cancellation; confirm no orphan service or FFmpeg process remains.

Theme-based editing
- Parse a user's brief into a versioned, validated, explainable plan: theme, requested duration/aspect, pacing, color, audio intent, transition/caption intent, and unsupported requests. Explicit user controls override defaults.
- Use local deterministic theme recipes as a no-model baseline. Add an optional on-device semantic vision/audio model only when it can be packaged or imported offline. Rank moments for the requested subject/action with confidence and show why a segment was selected; let users correct selections and undo every generated edit.
- Never claim a theme identified subjects when only technical heuristics changed pacing or grade. Preserve source media and never synthesize frames, people, faces, or scene replacements.
- Fix alternative selection so generated requests use the new brief and settings, not stale UI state. Report insufficient footage and unsupported requirements before rendering.

Training and data integrity
- Train only from explicit, attributable user ratings or labels. Staged footage, heuristics, and synthetic/demo samples are never ground-truth labels and never unlock production training.
- Store provenance, task, project/style scope, input features, schema version, and timestamps for every example. Exclude malformed/non-finite data. Train/evaluate on consistent features and use the same feature definition at inference. Never report a model as used unless its adjustment changed the plan.
- Handle old unmarked synthetic feedback conservatively: do not guess which rows are real; provide a review/quarantine or explicit migration UI and retain recoverability.
- Use enough real examples for meaningful evaluation. Report class balance, holdout size, baseline, uncertainty, and model limitations. Keep promotion gated and rollback available. Keep pacing training separate from any future semantic theme model.

Reliability and safety
- Review IPC payload validation, path traversal/symlink handling, file import limits, renderer error states, storage moves/backups, render cancellation, and external installer validation. Bound CPU, memory, disk, and job concurrency for local models.
- Avoid silent broad exception fallbacks when they hide lost analysis; show a useful warning and retain a safe basic-edit path.
- Add or update focused tests for offline behavior, theme parsing/precedence, semantic confidence, dataset provenance, train/inference feature parity, service startup/shutdown, update URL restrictions, and the complete project-import-plan-render workflow.
- Run Python tests, TypeScript typecheck, lint, packaging, and a disconnected Windows install/launch check. Record actual results; do not claim verification that was not run.
- Update the offline guide, training guide, feature list, roadmap, known limitations, and release/setup docs so they agree with the shipped behavior.

Deliver: implement the necessary changes, summarize what changed, list remaining limitations and risks, report each validation command/result, and provide exact local run/build steps.
```
