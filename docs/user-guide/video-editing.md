# Video Editing User Guide

The ReelForge AI Editor provides an intuitive timeline workspace combining AI-assisted planning with precise manual control.

## Editing Workflow

1. **Select or Create a Project**: Choose an existing project or create a new one from the Projects page.
2. **Import Source Footage**: Add your original clips to the Media Library. The app probes video resolution, frame rate, duration, and extracts thumbnails.
3. **Generate an Editing Plan**:
   - Choose a target duration (e.g. 15s, 30s, 60s).
   - Select an export preset: 9:16 Vertical HD (1080×1920), 9:16 Vertical Fast (720×1280), 4:5 Portrait Feed (1080×1350), 16:9 Landscape HD (1920×1080), or 1:1 Square Feed (1080×1080), with selectable FPS and CRF.
   - (Optional) Enter an **Editing Brief**, such as *"food reel showing pasta, 30 seconds vertical, fast cuts, keep original colors"*.
   - Click **Generate Timeline** or **Generate 3 alternative edits** to explore dynamic, cinematic, or balanced pacing styles.
   - Review the **Explainable plan summary** below the timeline: it explicitly states whether selection used **Technical heuristics only** or an active **Local semantic model + heuristics**, what pacing adjustment (if any) applied, and any unsupported requests or analysis warnings.
4. **Timeline Adjustments & Review**:
   - **Subject Review & Correction**: Use **Approve** / **Flag** buttons on each clip to review generated selections (undoable via the 50-step Undo/Redo stack).
   - **Trim & Speed**: Adjust in/out points and playback speed (0.25x to 4x).
   - **Reorder & Remove**: Move clips up/down in the track sequence or remove unneeded cuts.
   - **Transitions**: Apply cut, fade from black, crossfade, wipe left, wipe right, slide up, slide down, or dissolve with editable transition durations.
   - **Per-Clip Color Grading & 3D LUTs**: Tweak exposure, contrast, saturation, and temperature sliders, apply 6 built-in presets, or import custom `.cube` 3D LUT files (4 built-in cinematic LUTs included) with 1-click "Apply LUT to all".
   - **Multi-Track Audio Mixing**: Add independent Background Music (volume, loop toggle, sidechain auto-ducking attenuation) and Voiceover tracks (volume, start delay).
   - **Stabilization**: Toggle per-clip conventional FFmpeg deshaking.
   - **Reframe Crop**: Adjust X/Y source crop offsets to center the subject in vertical 9:16 reels.
   - **Text Overlays & Animated Captions**: Add timed captions with 5 style presets, 4 animation presets, custom font size, and real-time 10% safe-area preview overlay.
5. **Undo / Redo & Checkpoints**:
   - Enjoy 50 steps of in-session Undo and Redo (`Ctrl+Z` / `Ctrl+Y`).
   - Saved project versions create permanent checkpoints; open the History panel to restore any earlier timeline version.
6. **Rendering & Export Quality Report**:
   - Click **Render** to launch background FFmpeg export.
   - When complete, the app runs an automated post-render QA scan for sustained black intervals, audio clipping, and EBU R128 integrated loudness (LUFS).
