import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Any

from app.services.multimodal.providers import CapabilityUnavailableError, resolve_executable


def resolve_ffmpeg_path(configured_path: str = "") -> str | None:
    return resolve_executable("ffmpeg", configured_path)


def resolve_ffprobe_path(configured_path: str = "") -> str | None:
    return resolve_executable("ffprobe", configured_path)


def ffmpeg_is_available(configured_path: str = "") -> bool:
    return bool(resolve_ffmpeg_path(configured_path))


def ffprobe_is_available(configured_path: str = "") -> bool:
    return bool(resolve_ffprobe_path(configured_path))


def check_video_frame_extraction_plan(
    *,
    file_path: str | Path,
    interval_seconds: int = 5,
    max_frames: int = 30,
    ffmpeg_cmd: str = "",
) -> dict[str, Any]:
    """Validate FFmpeg availability and return bounded frame extraction parameters."""
    resolved = resolve_ffmpeg_path(ffmpeg_cmd)
    if not resolved:
        raise CapabilityUnavailableError(
            "FFmpeg is not installed on this system. Install ffmpeg to enable video frame extraction."
        )
    return {
        "source": Path(file_path).name,
        "interval_seconds": max(1, int(interval_seconds)),
        "max_frames": max(1, min(int(max_frames), 120)),
        "ffmpeg_available": True,
        "ffmpeg_path": resolved,
    }


def _probe_video_sync(file_path: Path, ffprobe_exe: str) -> dict[str, Any]:
    cmd = [
        ffprobe_exe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    if proc.returncode != 0:
        raise CapabilityUnavailableError(f"ffprobe failed (exit {proc.returncode}).")
    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format") or {}
    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
        None,
    )
    audio_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "audio"),
        None,
    )
    duration_s = float(fmt.get("duration") or 0.0)
    return {
        "duration_ms": int(duration_s * 1000) if duration_s > 0 else None,
        "format_name": fmt.get("format_name"),
        "bit_rate": int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
        "width": video_stream.get("width") if video_stream else None,
        "height": video_stream.get("height") if video_stream else None,
        "video_codec": video_stream.get("codec_name") if video_stream else None,
        "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
        "frame_rate": video_stream.get("r_frame_rate") if video_stream else None,
    }


async def probe_video_metadata(
    file_path: str | Path,
    *,
    ffprobe_cmd: str = "",
) -> dict[str, Any]:
    """Run ffprobe to extract real container, video, and audio stream metadata."""
    ffprobe_exe = resolve_ffprobe_path(ffprobe_cmd)
    if not ffprobe_exe:
        raise CapabilityUnavailableError("FFprobe is not available on this system.")
    return await asyncio.to_thread(_probe_video_sync, Path(file_path), ffprobe_exe)


def _extract_frames_sync(
    file_path: Path,
    output_dir: Path,
    interval_seconds: int,
    max_frames: int,
    ffmpeg_exe: str,
) -> list[dict[str, Any]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    # Remove any old extracted frames in this document directory before re-running
    for old in output_dir.glob("frame_*.jpg"):
        old.unlink(missing_ok=True)

    safe_interval = max(1, int(interval_seconds))
    safe_max = max(1, min(int(max_frames), 120))
    pattern = str(output_dir / "frame_%04d.jpg")

    cmd = [
        ffmpeg_exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(file_path),
        "-vf",
        f"fps=1/{safe_interval}",
        "-frames:v",
        str(safe_max),
        "-q:v",
        "4",
        pattern,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or f"exit {proc.returncode}"
        raise CapabilityUnavailableError(f"FFmpeg frame extraction failed: {err}")

    frames: list[dict[str, Any]] = []
    for idx, frame_path in enumerate(sorted(output_dir.glob("frame_*.jpg")), start=1):
        raw = frame_path.read_bytes()
        frames.append(
            {
                "frame_number": idx,
                "timestamp_ms": (idx - 1) * safe_interval * 1000,
                "path": str(frame_path),
                "filename": frame_path.name,
                "size_bytes": len(raw),
                "sha256_hash": hashlib.sha256(raw).hexdigest(),
                "content_type": "image/jpeg",
            }
        )
    return frames


async def extract_video_frames(
    file_path: str | Path,
    output_dir: str | Path,
    *,
    interval_seconds: int = 5,
    max_frames: int = 30,
    ffmpeg_cmd: str = "",
) -> list[dict[str, Any]]:
    """Extract bounded JPEG keyframes from a video file using real FFmpeg."""
    ffmpeg_exe = resolve_ffmpeg_path(ffmpeg_cmd)
    if not ffmpeg_exe:
        raise CapabilityUnavailableError(
            "FFmpeg is not installed on this system. Install ffmpeg to enable video frame extraction."
        )
    return await asyncio.to_thread(
        _extract_frames_sync,
        Path(file_path),
        Path(output_dir),
        interval_seconds,
        max_frames,
        ffmpeg_exe,
    )
