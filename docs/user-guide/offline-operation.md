# Offline Operation Guide

ReelForge AI's editing, analysis, project storage, rendering, and feedback training run on the local computer. A network connection is not required to import media, build an edit, render an export, or train the pacing preference model.

## Local components

- Projects, settings, references, and feedback are stored in the local SQLite database and configured storage folders.
- The installed desktop package includes the processing service, FFmpeg, and FFprobe. Development builds use the local Python environment and installed desktop dependencies.
- Scene analysis, moment scoring, theme presets, timeline planning, rendering, and preference training run locally.
- **Optional local semantic model**: ReelForge AI never downloads models at runtime. Users can import a SHA-256-verified local pacing checkpoint (`.json`) or an optional local ONNX image-classification package (`manifest.json`, `.onnx`, `labels.json`) in **Model Manager**. When no vision model is active, theme editing honestly reports `Technical heuristics only`.
- **Service reliability**: Electron retries startup on port conflicts (up to 3 attempts), sets `NO_PROXY=127.0.0.1,localhost`, applies per-endpoint request timeouts, and terminates the full process tree on shutdown or FFmpeg cancellation.
- Optional Ollama inference is restricted to loopback addresses (`localhost`, `127.0.0.1`, or `::1`). It can use a model already installed on the computer without internet access.

## Network behavior

- The app does not check for updates in the background or when the Updates page opens. **Check online for updates** is a manual action; downloaded and local installers undergo SHA-256 (when published) and Windows Authenticode checks (`HashMismatch` and `NotTrusted` are blocked). Local installers can be discovered and launched without a connection.
- OpenAI brief parsing is unavailable by default. It requires both `OPENAI_API_KEY` and `REELFORGE_ALLOW_CLOUD_LLM=1` in the processing service environment. When enabled, editing briefs are sent to OpenAI; leave this setting unset for fully local use.
- The renderer's development server may use a localhost websocket for hot reload. This is development-only and is not used by packaged builds.

## Training data

Only explicit **Too Fast** and **Too Slow** ratings from generated timelines are used to train the pacing model. Staged reference videos are not labels, and generated demo samples are excluded from training. At least 8 verified ratings, with at least 3 in each class, are required before a candidate can be evaluated (30+ balanced ratings are recommended for reliable evaluation). Legacy unmarked rows, synthetic demo rows, and reel-derived rows are quarantined/excluded and counted explicitly in the Dataset Manifest.

For actual semantic selection such as “use the clips showing food” or “choose the shots with the speaker,” import and activate a verified local ONNX vision model package in **Model Manager**. No pretrained semantic model is bundled with the installer; without one, built-in theme presets adjust pacing, grade, and local technical heuristics only.
