"""FFmpeg-based timeline renderer.

Builds a filter graph from a validated Timeline and executes it as a
safe subprocess argument array. Never concatenates model- or
user-supplied strings into a shell command; FFmpeg filter expressions
are built from numeric/validated fields only, and text overlay content
is escaped for the drawtext filter.
"""

from __future__ import annotations

import subprocess
import os
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.timeline.schema import Clip, Timeline


class RenderError(RuntimeError):
    pass


class RenderCancelled(RenderError):
    pass


@dataclass(frozen=True)
class RenderProgress:
    stage: str
    percent: float | None = None
    frames: int | None = None
    fps: float | None = None
    speed: str | None = None
    eta_seconds: float | None = None


def _parse_time_str(time_str: str) -> float | None:
    try:
        parts = time_str.split(":")
        if len(parts) == 3:
            return float(parts[0]) * 3600.0 + float(parts[1]) * 60.0 + float(parts[2])
    except Exception:
        pass
    return None


_ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg"}


def _fontfile_option(extra_font_dirs: list[Path] | None = None) -> str:
    candidates: list[Path] = []
    for folder in extra_font_dirs or []:
        if folder.is_dir():
            candidates.extend(sorted(folder.glob("*.ttf")))
            candidates.extend(sorted(folder.glob("*.otf")))
    candidates.extend(
        [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
         Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"]
        if sys.platform == "win32"
        else [Path("/System/Library/Fonts/Supplemental/Arial.ttf")]
        if sys.platform == "darwin"
        else [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf")]
    )
    font_path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if font_path is None:
        return ""
    escaped_path = str(font_path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return f"fontfile='{escaped_path}':"


def _validate_audio_track_path(raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    candidate = Path(raw_path).resolve()
    if not candidate.is_file() or candidate.is_symlink():
        raise RenderError(f"Audio track file not found or invalid: {raw_path}")
    if candidate.suffix.lower() not in _ALLOWED_AUDIO_EXTENSIONS:
        raise RenderError(f"Unsupported audio track extension: {candidate.suffix}")
    return candidate


def _terminate_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32" and process.pid:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                timeout=5,
                check=False,
            )
            process.wait(timeout=5)
            return
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        process.terminate()
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        try:
            process.kill()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _atempo_chain(speed: float) -> str:
    """Build legal chained atempo filters (each factor must be 0.5–2)."""
    factors = []
    remaining = speed
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={factor:.6f}" for factor in factors)


def build_filter_graph(
    timeline: Timeline,
    media_paths: dict[str, Path],
    media_has_audio: dict[str, bool] | None = None,
    caption_text_paths: list[Path] | None = None,
    allowed_lut_dir: Path | None = None,
) -> tuple[list[str], str, str, str]:
    """Build the ffmpeg input args and filter_complex graph for a timeline.

    Returns (input_args, filter_complex, final_video_label, final_audio_label)
    collapsed into (input_args, filter_complex_str, video_out, audio_out)
    via a 4-tuple below for clarity.
    """
    video_track = next((t for t in timeline.tracks if t.kind == "video" and t.clips), None)
    if video_track is None:
        raise RenderError("Timeline has no video track with clips")

    export = timeline.export_settings
    input_args: list[str] = []
    filter_parts: list[str] = []
    video_labels: list[str] = []
    audio_labels: list[str] = []

    ordered_clips = sorted(video_track.clips, key=lambda c: c.timeline_position_seconds)
    for index, clip in enumerate(ordered_clips):
        source_path = media_paths.get(clip.source_media_id)
        if source_path is None:
            raise RenderError(f"No resolved file path for media {clip.source_media_id}")

        input_args.extend(["-i", str(source_path)])

        v_label = f"v{index}"
        a_label = f"a{index}"

        color = clip.color
        eq_parts = []
        if color.exposure:
            eq_parts.append(f"brightness={color.exposure:.3f}")
        if color.contrast:
            eq_parts.append(f"contrast={1.0 + color.contrast:.3f}")
        if color.saturation:
            eq_parts.append(f"saturation={1.0 + color.saturation:.3f}")
        eq_filter = f",eq={':'.join(eq_parts)}" if eq_parts else ""
        temperature_filter = (
            f",colorbalance=rs={color.temperature * 0.18:.3f}:bs={-color.temperature * 0.18:.3f}"
            if color.temperature
            else ""
        )
        lut_filter = ""
        if color.lut_path:
            lut_file = Path(color.lut_path).resolve()
            if not lut_file.is_file() or lut_file.is_symlink() or lut_file.suffix.lower() != ".cube":
                raise RenderError(f"LUT file not found or invalid: {color.lut_path}")
            if allowed_lut_dir is not None:
                try:
                    lut_file.relative_to(allowed_lut_dir.resolve())
                except ValueError as exc:
                    raise RenderError(f"LUT path escapes managed LUT storage: {color.lut_path}") from exc
            escaped_lut = str(lut_file).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
            lut_filter = f",lut3d=file='{escaped_lut}':interp=tetrahedral"
        stabilization_filter = ",deshake=rx=16:ry=16:edge=blank" if clip.stabilize else ""
        fade_in_filter = (
            f",fade=t=in:st=0:d={clip.transition_duration_seconds:.3f}"
            if clip.transition_in == "fade" and clip.transition_duration_seconds > 0
            else ""
        )

        video_filter = (
            f"[{index}:v]trim=start={clip.source_in_seconds:.3f}:end={clip.source_out_seconds:.3f},"
            f"setpts=(PTS-STARTPTS)/{clip.playback_speed:.6f},"
            f"scale={export.width}:{export.height}:force_original_aspect_ratio=increase,"
            f"crop={export.width}:{export.height}:"
            f"x=(iw-ow)*{clip.reframe_x:.4f}:y=(ih-oh)*{clip.reframe_y:.4f}"
            f"{eq_filter}{temperature_filter}{lut_filter}{stabilization_filter}{fade_in_filter},"
            f"fps={export.frame_rate:.3f},settb=AVTB,format=yuv420p[{v_label}]"
        )
        filter_parts.append(video_filter)
        video_labels.append(f"[{v_label}]")

        audio = clip.audio
        if media_has_audio is not None and not media_has_audio.get(clip.source_media_id, False):
            audio_filter = (
                f"anullsrc=r=48000:cl=stereo,atrim=duration={clip.duration_seconds:.3f},"
                f"asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:channel_layouts=stereo[{a_label}]"
            )
        else:
            gain_factor = 0.0 if audio.gain_db <= -40.0 else (10 ** (audio.gain_db / 20))
            fade_parts = []
            if audio.fade_in_seconds > 0:
                fade_parts.append(f"afade=t=in:st=0:d={audio.fade_in_seconds:.3f}")
            elif clip.transition_in == "fade" and clip.transition_duration_seconds > 0:
                fade_parts.append(f"afade=t=in:st=0:d={clip.transition_duration_seconds:.3f}")
            if audio.fade_out_seconds > 0:
                fade_out_st = max(0.0, clip.duration_seconds - audio.fade_out_seconds)
                fade_parts.append(f"afade=t=out:st={fade_out_st:.3f}:d={audio.fade_out_seconds:.3f}")
            afade_chain = f",{','.join(fade_parts)}" if fade_parts else ""
            audio_filter = (
                f"[{index}:a]atrim=start={clip.source_in_seconds:.3f}:end={clip.source_out_seconds:.3f},"
                f"asetpts=PTS-STARTPTS,{_atempo_chain(clip.playback_speed)},"
                f"volume={gain_factor:.4f},aresample=48000,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo"
                f"{afade_chain}"
                f"[{a_label}]"
            )
        filter_parts.append(audio_filter)
        audio_labels.append(f"[{a_label}]")

    current_video = video_labels[0]
    current_audio = audio_labels[0]
    accumulated_duration = ordered_clips[0].duration_seconds
    xfade_transitions = {
        "crossfade": "fade",
        "fade": "fade",
        "wipeleft": "wipeleft",
        "wiperight": "wiperight",
        "slideup": "slideup",
        "slidedown": "slidedown",
        "dissolve": "dissolve",
    }
    for index, clip in enumerate(ordered_clips[1:], start=1):
        next_video = video_labels[index]
        next_audio = audio_labels[index]
        output_video = f"[joinv{index}]"
        output_audio = f"[joina{index}]"
        transition_duration = clip.transition_duration_seconds
        if clip.transition_in in xfade_transitions:
            trans_name = xfade_transitions[clip.transition_in]
            if transition_duration <= 0 or transition_duration > min(accumulated_duration, clip.duration_seconds):
                raise RenderError(f"Invalid {clip.transition_in} duration on clip {clip.id}")
            offset = accumulated_duration - transition_duration
            filter_parts.append(
                f"{current_video}{next_video}xfade=transition={trans_name}:duration={transition_duration:.3f}:"
                f"offset={offset:.3f}{output_video}"
            )
            filter_parts.append(
                f"{current_audio}{next_audio}acrossfade=d={transition_duration:.3f}:c1=tri:c2=tri{output_audio}"
            )
            accumulated_duration += clip.duration_seconds - transition_duration
        else:
            filter_parts.append(f"{current_video}{next_video}concat=n=2:v=1:a=0{output_video}")
            filter_parts.append(f"{current_audio}{next_audio}concat=n=2:v=0:a=1{output_audio}")
            accumulated_duration += clip.duration_seconds
        current_video = output_video
        current_audio = output_audio

    video_output = current_video
    audio_output = current_audio
    caption_index = 0
    overlays = [overlay for track in timeline.tracks if track.kind == "text" for overlay in track.overlays]
    if overlays and (caption_text_paths is None or len(caption_text_paths) != len(overlays)):
        raise ValueError("A text file must be prepared for each caption overlay")
    for overlay, caption_path in zip(overlays, caption_text_paths or []):
        y_expression = {
            "top": "h*0.10",
            "center": "(h-text_h)/2",
            "bottom": "h-text_h-h*0.10",
        }[overlay.position]

        style = getattr(overlay, "style_preset", "default")
        if style == "bold_yellow":
            style_opts = "fontsize=h/15:fontcolor=yellow:borderw=4:bordercolor=black:shadowcolor=black@0.6:shadowx=3:shadowy=3"
        elif style == "minimal_white":
            style_opts = "fontsize=h/18:fontcolor=white:borderw=1:bordercolor=black@0.4:shadowcolor=black@0.6:shadowx=2:shadowy=2"
        elif style == "cinematic_box":
            style_opts = "fontsize=h/19:fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=8"
        elif style == "neon_cyan":
            style_opts = "fontsize=h/16:fontcolor=0x00FFFF:borderw=4:bordercolor=0x003366:shadowcolor=0x00FFFF@0.5:shadowx=0:shadowy=0"
        else:
            style_opts = "fontsize=h/18:fontcolor=white:borderw=3:bordercolor=black"

        if getattr(overlay, "font_size", 0) > 0:
            fs = overlay.font_size
            style_opts = f"fontsize={fs}:" + ":".join(p for p in style_opts.split(":") if not p.startswith("fontsize="))

        anim = getattr(overlay, "animation_preset", "none")
        st = overlay.start_seconds
        et = overlay.end_seconds

        anim_opts = ""
        if anim == "pop_in":
            anim_opts = f":alpha='if(lt(t-{st:.3f}\\,0.12)\\,(t-{st:.3f})/0.12\\,1)'"
        elif anim == "slide_up":
            y_expression = f"{y_expression}+if(lt(t-{st:.3f}\\,0.2)\\,(1-(t-{st:.3f})/0.2)*30\\,0)"
        elif anim == "fade":
            anim_opts = f":alpha='if(lt(t-{st:.3f}\\,0.18)\\,(t-{st:.3f})/0.18\\,if(gt(t\\,{et:.3f}-0.18)\\,({et:.3f}-t)/0.18\\,1))'"

        next_label = f"[caption{caption_index}]"
        filter_parts.append(
            f"{video_output}drawtext={_fontfile_option()}textfile='{caption_path.name}':expansion=none:{style_opts}:"
            f"x=(w-text_w)/2:y={y_expression}{anim_opts}:enable='between(t\\,{st:.3f}\\,{et:.3f})'{next_label}"
        )
        video_output = next_label
        caption_index += 1

    # Multi-track audio mixing: Voiceover & Background Music with Auto-Ducking
    speech_audio = audio_output
    bgm = getattr(timeline, "background_music", None)
    vo = getattr(timeline, "voiceover", None)
    next_input_index = len(input_args) // 2

    vo_path = _validate_audio_track_path(vo.media_path) if vo else None
    if vo and vo_path:
        input_args.extend(["-i", str(vo_path)])
        vo_idx = next_input_index
        next_input_index += 1
        vo_gain = 0.0 if vo.volume_db <= -40.0 else (10 ** (vo.volume_db / 20))
        vo_delay_ms = max(0, int(vo.start_time_seconds * 1000))
        vo_label = "[vo_track]"
        filter_parts.append(
            f"[{vo_idx}:a]volume={vo_gain:.4f},adelay={vo_delay_ms}|{vo_delay_ms},"
            f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo{vo_label}"
        )
        mixed_speech_label = "[speech_with_vo]"
        filter_parts.append(
            f"{speech_audio}{vo_label}amix=inputs=2:duration=first:dropout_transition=2:normalize=0{mixed_speech_label}"
        )
        speech_audio = mixed_speech_label

    bgm_path = _validate_audio_track_path(bgm.media_path) if bgm else None
    if bgm and bgm_path:
        input_args.extend(["-i", str(bgm_path)])
        bgm_idx = next_input_index
        next_input_index += 1
        bgm_gain = 0.0 if bgm.volume_db <= -40.0 else (10 ** (bgm.volume_db / 20))
        bgm_fade_in = f"afade=t=in:st=0:d={bgm.fade_in_seconds:.3f}" if bgm.fade_in_seconds > 0 else ""
        fade_out_st = max(0.0, accumulated_duration - bgm.fade_out_seconds)
        bgm_fade_out = f"afade=t=out:st={fade_out_st:.3f}:d={bgm.fade_out_seconds:.3f}" if bgm.fade_out_seconds > 0 else ""
        fade_chain = f",{','.join(f for f in [bgm_fade_in, bgm_fade_out] if f)}" if (bgm_fade_in or bgm_fade_out) else ""
        loop_filter = "aloop=loop=-1:size=2e+09," if bgm.loop else ""

        bgm_base_label = "[bgm_base]"
        filter_parts.append(
            f"[{bgm_idx}:a]{loop_filter}atrim=0:{accumulated_duration:.3f},"
            f"asetpts=PTS-STARTPTS,volume={bgm_gain:.4f},aresample=48000,"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo{fade_chain}{bgm_base_label}"
        )

        if bgm.ducking_enabled:
            bgm_ducked_label = "[bgm_ducked]"
            # Map user attenuation (-30..0 dB) into a bounded sidechain ratio (1.5..12).
            attenuation = abs(float(bgm.ducking_attenuation_db))
            ratio = max(1.5, min(12.0, 1.0 + attenuation / 3.0))
            filter_parts.append(
                f"{bgm_base_label}{speech_audio}sidechaincompress=threshold=0.06:ratio={ratio:.2f}:attack=50:release=350:makeup=1{bgm_ducked_label}"
            )
            final_audio_label = "[final_mix]"
            filter_parts.append(
                f"{speech_audio}{bgm_ducked_label}amix=inputs=2:duration=first:dropout_transition=2:normalize=0{final_audio_label}"
            )
            audio_output = final_audio_label
        else:
            final_audio_label = "[final_mix]"
            filter_parts.append(
                f"{speech_audio}{bgm_base_label}amix=inputs=2:duration=first:dropout_transition=2:normalize=0{final_audio_label}"
            )
            audio_output = final_audio_label

    filter_complex = ";".join(filter_parts)
    return input_args, filter_complex, video_output, audio_output


def render_timeline(
    ffmpeg_path: Path,
    timeline: Timeline,
    media_paths: dict[str, Path],
    output_path: Path,
    on_progress=None,
    cancelled: Callable[[], bool] | None = None,
    media_has_audio: dict[str, bool] | None = None,
    allowed_lut_dir: Path | None = None,
) -> Path:
    overlays = [overlay for track in timeline.tracks if track.kind == "text" for overlay in track.overlays]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reelforge-captions-", dir=output_path.parent) as caption_dir:
        caption_paths = []
        for index, overlay in enumerate(overlays):
            caption_path = Path(caption_dir) / f"caption-{index:04d}.txt"
            caption_path.write_text(overlay.text, encoding="utf-8", newline="\n")
            caption_paths.append(caption_path)
        return _render_timeline_with_caption_files(
            ffmpeg_path,
            timeline,
            media_paths,
            output_path,
            caption_paths,
            on_progress=on_progress,
            cancelled=cancelled,
            media_has_audio=media_has_audio,
            allowed_lut_dir=allowed_lut_dir,
        )


def _render_timeline_with_caption_files(
    ffmpeg_path: Path,
    timeline: Timeline,
    media_paths: dict[str, Path],
    output_path: Path,
    caption_text_paths: list[Path],
    on_progress=None,
    cancelled: Callable[[], bool] | None = None,
    media_has_audio: dict[str, bool] | None = None,
    allowed_lut_dir: Path | None = None,
) -> Path:
    """Render the given timeline to `output_path` using FFmpeg."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    input_args, filter_complex, video_out, audio_out = build_filter_graph(
        timeline,
        media_paths,
        media_has_audio,
        caption_text_paths,
        allowed_lut_dir=allowed_lut_dir,
    )

    if on_progress:
        on_progress(RenderProgress(stage="building_filter_graph", percent=0.0))

    export = timeline.export_settings
    args = [
        str(ffmpeg_path),
        "-y",
        "-progress", "pipe:1",
        *input_args,
        "-filter_complex", filter_complex,
        "-map", video_out,
        "-map", audio_out,
        "-c:v", export.video_codec,
        "-crf", str(export.crf),
        "-c:a", export.audio_codec,
        "-movflags", "+faststart",
        str(output_path),
    ]

    if on_progress:
        on_progress(RenderProgress(stage="encoding", percent=0.0))

    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as stderr_file:
        caption_work_dir = caption_text_paths[0].parent if caption_text_paths else None
        process = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            text=True,
            bufsize=1,
            cwd=caption_work_dir,
        )

        def _handle_progress_data(data: dict[str, str]):
            if not on_progress:
                return
            out_time_us: int | None = None
            if "out_time_us" in data and data["out_time_us"].isdigit():
                out_time_us = int(data["out_time_us"])
            elif "out_time_ms" in data and data["out_time_ms"].isdigit():
                val = int(data["out_time_ms"])
                out_time_us = val if val > 1000 else val * 1000
            elif "out_time" in data:
                parsed_secs = _parse_time_str(data["out_time"])
                if parsed_secs is not None:
                    out_time_us = int(parsed_secs * 1_000_000)

            percent = None
            current_seconds = None
            if out_time_us is not None and timeline.total_duration_seconds > 0:
                current_seconds = out_time_us / 1_000_000.0
                percent = min(1.0, max(0.0, current_seconds / timeline.total_duration_seconds))

            frames = int(data["frame"]) if "frame" in data and data["frame"].isdigit() else None
            fps = None
            if "fps" in data:
                try:
                    fps = float(data["fps"])
                except ValueError:
                    fps = None

            speed_str = data.get("speed", "").strip() or None
            eta_seconds = None
            if speed_str and speed_str != "N/A" and current_seconds is not None and percent is not None and percent < 0.999:
                try:
                    speed_num = float(speed_str.rstrip("x").strip())
                    if speed_num > 0.01:
                        remaining_seconds = timeline.total_duration_seconds - current_seconds
                        eta_seconds = max(0.0, remaining_seconds / speed_num)
                except ValueError:
                    pass

            on_progress(
                RenderProgress(
                    stage="encoding",
                    percent=percent,
                    frames=frames,
                    fps=fps,
                    speed=speed_str,
                    eta_seconds=eta_seconds,
                )
            )

        def _read_stdout():
            if process.stdout is None:
                return
            current_data: dict[str, str] = {}
            for raw_line in iter(process.stdout.readline, ""):
                line = raw_line.strip()
                if not line:
                    continue
                if "=" in line:
                    key, _, value = line.partition("=")
                    current_data[key.strip()] = value.strip()
                    if key.strip() == "progress":
                        _handle_progress_data(current_data)
                        current_data = {}

        progress_thread = threading.Thread(target=_read_stdout, daemon=True)
        progress_thread.start()

        started = time.monotonic()
        while process.poll() is None:
            if cancelled and cancelled():
                _terminate_process_tree(process)
                if process.stdout:
                    try:
                        process.stdout.close()
                    except Exception:
                        pass
                progress_thread.join(timeout=1.0)
                output_path.unlink(missing_ok=True)
                raise RenderCancelled("Render cancelled")
            if time.monotonic() - started > 600.0:
                _terminate_process_tree(process)
                if process.stdout:
                    try:
                        process.stdout.close()
                    except Exception:
                        pass
                progress_thread.join(timeout=1.0)
                stderr_file.seek(0)
                stderr = stderr_file.read()
                output_path.unlink(missing_ok=True)
                raise RenderError(f"ffmpeg render timed out: {stderr.strip()[-2000:]}")
            time.sleep(0.1)

        progress_thread.join(timeout=2.0)
        stderr_file.seek(0)
        stderr = stderr_file.read()
    if process.returncode != 0:
        output_path.unlink(missing_ok=True)
        raise RenderError(f"ffmpeg render failed (exit {process.returncode}): {stderr.strip()[-2000:]}")

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RenderError("ffmpeg reported success but produced no output file")

    if on_progress:
        on_progress(RenderProgress(stage="complete", percent=1.0))

    return output_path
