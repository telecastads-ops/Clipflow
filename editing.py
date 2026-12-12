"""Clip trimming with ffmpeg. Arguments are validated numbers only; no shell is used."""
from __future__ import annotations

import shutil
import subprocess

from app.services.http import PermanentError

MIN_CLIP_SECONDS = 1.0
TIMEOUT_SECONDS = 900


def validate_range(start: float | None, end: float | None, total: float | None) -> list[str]:
    errs = []
    s = 0.0 if start is None else start
    if s < 0:
        errs.append("Trim start cannot be negative")
    if end is not None:
        if end <= s + MIN_CLIP_SECONDS - 1e-9:
            errs.append(f"Trim end must be at least {MIN_CLIP_SECONDS:g} second after trim start")
        if total is not None and end > total + 0.05:
            errs.append(f"Trim end is past the end of the clip ({total:.1f} s)")
    if total is not None and s >= total:
        errs.append("Trim start is past the end of the clip")
    return errs


def build_ffmpeg_args(src: str, dst: str, start: float, end: float | None, ffmpeg: str = "ffmpeg") -> list[str]:
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-ss", f"{start:.3f}"]
    if end is not None:
        args += ["-to", f"{end:.3f}"]
    args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", dst]
    return args


def trim(src: str, dst: str, start: float, end: float | None, ffmpeg: str = "ffmpeg") -> None:
    if shutil.which(ffmpeg) is None:
        raise PermanentError("ffmpeg is not installed on the server; trimming is unavailable")
    try:
        res = subprocess.run(build_ffmpeg_args(src, dst, start, end, ffmpeg), capture_output=True,
                             text=True, timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise PermanentError("Trimming took too long and was stopped") from exc
    if res.returncode != 0:
        raise PermanentError("ffmpeg could not trim this clip: " + (res.stderr or "")[-300:])
