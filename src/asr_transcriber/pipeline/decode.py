"""解码归一阶段：ffprobe 嗅探 + ffmpeg 抽 16kHz 单声道 wav。

视频与音频走同一条路径——视频只是多一条"丢弃视频流"的参数，
因此框架不需要区分"视频模式/音频模式"。
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from asr_transcriber.core.errors import AudioDecodeError, FFmpegNotFoundError
from asr_transcriber.core.i18n import tr

log = logging.getLogger(__name__)

#: 支持的输入扩展名（拖拽过滤 + CLI 校验共用）
AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus", ".wma"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts", ".m4v", ".wmv"})
SUPPORTED_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

_TARGET_SAMPLE_RATE = 16000
_TIME_RE = re.compile(r"out_time=(\d+):(\d+):(\d+(?:\.\d+)?)")
_PROGRESS_MS_RE = re.compile(r"out_time_(?:ms|us)=(\d+)")


@dataclass(frozen=True)
class MediaInfo:
    """ffprobe 嗅探结果。"""

    path: Path
    duration: float
    has_audio: bool
    has_video: bool
    format_name: str = ""
    audio_codec: str = ""
    video_codec: str = ""
    sample_rate: int = 0
    channels: int = 0

    @property
    def media_kind(self) -> str:
        return "video" if self.has_video else "audio"


def find_ffmpeg() -> str:
    """定位 ffmpeg；支持环境变量与便携目录（.tools/ffmpeg/bin）。"""
    override = os.environ.get("FFMPEG_BINARY")
    if override and Path(override).is_file():
        return override
    from asr_transcriber.core.paths import portable_ffmpeg_dir

    portable = portable_ffmpeg_dir() / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if portable.is_file():
        return str(portable)
    from shutil import which

    found = which("ffmpeg")
    if found:
        return found
    raise FFmpegNotFoundError(
        tr("未找到 ffmpeg，请安装后把 ffmpeg 加入 PATH"),
        detail=tr("下载地址：https://www.gyan.dev/ffmpeg/builds/"),
    )


def find_ffprobe() -> str:
    override = os.environ.get("FFPROBE_BINARY")
    if override and Path(override).is_file():
        return override
    from asr_transcriber.core.paths import portable_ffmpeg_dir

    portable = portable_ffmpeg_dir() / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if portable.is_file():
        return str(portable)
    from shutil import which

    ffmpeg = os.environ.get("FFMPEG_BINARY")
    if ffmpeg:
        candidate = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if candidate.is_file():
            return str(candidate)
    found = which("ffprobe")
    if found:
        return found
    raise FFmpegNotFoundError(
        tr("未找到 ffprobe（通常与 ffmpeg 一起安装）"),
        detail=tr("请确认 ffmpeg/bin 已加入 PATH"),
    )


def is_supported_file(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def probe(path: Path) -> MediaInfo:
    """用 ffprobe 读取时长与流信息；只有 ffmpeg 时回退到解析 ffmpeg -i。"""
    if not path.is_file():
        raise AudioDecodeError(tr("文件不存在：{path}", path=path))
    if not is_supported_file(path):
        raise AudioDecodeError(
            tr("不支持的文件格式：{arg}", arg=path.suffix or tr('(无扩展名)')),
            detail=tr("支持：") + "、".join(sorted(SUPPORTED_EXTENSIONS)),
        )
    try:
        return _probe_with_ffprobe(path)
    except FFmpegNotFoundError:
        log.info("未找到 ffprobe，改用 ffmpeg -i 解析媒体信息")
        return _probe_with_ffmpeg(path)


def _probe_with_ffmpeg(path: Path) -> MediaInfo:
    """没有 ffprobe 时，从 `ffmpeg -i` 的 stderr 中解析时长与流信息。"""
    command = [find_ffmpeg(), "-hide_banner", "-i", str(path)]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=_no_window_flag(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AudioDecodeError(tr("无法启动 ffmpeg"), detail=str(exc)) from exc
    output = f"{completed.stderr or ''}\n{completed.stdout or ''}"
    if "Input #0" not in output:
        raise AudioDecodeError(
            tr("无法解析媒体文件（可能已损坏）"),
            detail=output.strip()[:800],
        )

    duration = 0.0
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
    if match:
        hours, minutes, seconds = match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    audio_line = next((line for line in output.splitlines() if "Audio:" in line and "Stream #" in line), "")
    video_line = next((line for line in output.splitlines() if "Video:" in line and "Stream #" in line), "")
    if not audio_line:
        raise AudioDecodeError(tr("文件里没有音轨，无法转录"))

    audio_codec = ""
    codec_match = re.search(r"Audio:\s*([A-Za-z0-9_]+)", audio_line)
    if codec_match:
        audio_codec = codec_match.group(1)
    video_codec = ""
    codec_match = re.search(r"Video:\s*([A-Za-z0-9_]+)", video_line)
    if codec_match:
        video_codec = codec_match.group(1)

    sample_rate = 0
    rate_match = re.search(r"Audio:.*?(\d+)\s*Hz", audio_line)
    if rate_match:
        sample_rate = int(rate_match.group(1))
    channels = 2 if "stereo" in audio_line else 1 if "mono" in audio_line else 0

    return MediaInfo(
        path=path,
        duration=duration,
        has_audio=True,
        has_video=bool(video_line),
        format_name="",
        audio_codec=audio_codec,
        video_codec=video_codec,
        sample_rate=sample_rate,
        channels=channels,
    )


def _probe_with_ffprobe(path: Path) -> MediaInfo:
    """用 ffprobe 读取时长与流信息。"""
    command = [
        find_ffprobe(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=_no_window_flag(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AudioDecodeError(tr("ffprobe 执行失败"), detail=str(exc)) from exc
    if completed.returncode != 0:
        raise AudioDecodeError(
            tr("无法解析媒体文件（可能已损坏）"),
            detail=(completed.stderr or "").strip()[:800],
        )

    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise AudioDecodeError(tr("ffprobe 输出无法解析"), detail=str(exc)) from exc

    streams = payload.get("streams") or []
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    fmt = payload.get("format") or {}

    duration = _to_float(fmt.get("duration")) or _to_float((audio or {}).get("duration")) or 0.0
    if duration <= 0 and audio is not None:
        duration = _duration_from_stream(audio)
    if not audio:
        raise AudioDecodeError(tr("文件里没有音轨，无法转录"))

    return MediaInfo(
        path=path,
        duration=duration,
        has_audio=True,
        has_video=video is not None,
        format_name=str(fmt.get("format_name", "")),
        audio_codec=str(audio.get("codec_name", "")),
        video_codec=str((video or {}).get("codec_name", "")),
        sample_rate=int(_to_float(audio.get("sample_rate")) or 0),
        channels=int(_to_float(audio.get("channels")) or 0),
    )


def _duration_from_stream(stream: dict) -> float:
    value = _to_float(stream.get("duration"))
    if value:
        return value
    samples = _to_float(stream.get("nb_frames"))
    rate = _to_float(stream.get("sample_rate"))
    if samples and rate:
        return samples / rate
    return 0.0


def extract_audio(
    source: Path,
    destination: Path,
    *,
    duration: float = 0.0,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """把任意音视频转成 16kHz / 单声道 / s16le wav。"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        find_ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(_TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        "-progress",
        "pipe:1",
        "-nostats",
        str(destination),
    ]
    log.info("抽取音轨：%s → %s", source.name, destination.name)
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_no_window_flag(),
        )
    except OSError as exc:
        raise AudioDecodeError(tr("无法启动 ffmpeg"), detail=str(exc)) from exc

    stderr_tail: list[str] = []

    def _drain_stderr() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            stderr_tail.append(line.rstrip())
            if len(stderr_tail) > 60:
                stderr_tail.pop(0)

    stderr_thread = threading.Thread(target=_drain_stderr, name="ffmpeg-stderr", daemon=True)
    stderr_thread.start()

    assert process.stdout is not None
    for line in process.stdout:
        if cancel_event is not None and cancel_event.is_set():
            process.kill()
            from asr_transcriber.core.errors import TaskCancelled

            raise TaskCancelled()
        line = line.strip()
        seconds = _parse_progress(line)
        if seconds is not None and duration > 0 and on_progress is not None:
            on_progress(min(0.99, seconds / duration))

    returncode = process.wait()
    stderr_thread.join(timeout=2)
    if cancel_event is not None and cancel_event.is_set():
        from asr_transcriber.core.errors import TaskCancelled

        raise TaskCancelled()
    if returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        raise AudioDecodeError(
            tr("抽取音轨失败（文件可能没有可解码的音轨）"),
            detail="\n".join(stderr_tail[-15:]),
        )
    if on_progress is not None:
        on_progress(1.0)
    log.info("音轨已生成：%s（%.2f MB）", destination.name, destination.stat().st_size / 1024**2)
    return destination


def _parse_progress(line: str) -> float | None:
    match = _TIME_RE.search(line)
    if match:
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    match = _PROGRESS_MS_RE.search(line)
    if match:
        # ffmpeg 的 out_time_ms 实际单位是微秒
        return int(match.group(1)) / 1_000_000
    return None


def _to_float(value: object) -> float | None:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _no_window_flag() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0
