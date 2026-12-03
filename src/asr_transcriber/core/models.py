"""领域模型：任务、片段、时间轴、引擎能力。

这些类型是"框架"与"引擎"之间唯一的契约，任何引擎适配器都必须把自家输出
转换成这里定义的 :class:`TranscriptResult` / :class:`Segment` / :class:`Word`。
框架其余部分不感知任何具体模型。
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

MediaKind = Literal["audio", "video"]
LanguageMode = Literal["auto", "zh", "en", "ja"]
TaskStatusLiteral = Literal["queued", "preprocessing", "transcribing", "completed", "failed", "cancelled"]

#: 规范化语言代码 → 人类可读名称
LANGUAGE_NAMES: dict[str, str] = {
    "zh": "中文",
    "en": "英语",
    "ja": "日语",
    "yue": "粤语",
    "ko": "韩语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "ru": "俄语",
    "pt": "葡萄牙语",
    "it": "意大利语",
    "auto": "自动",
    "unknown": "未知",
}


def language_display(code: str | None) -> str:
    """把语言代码转成界面展示文本（随界面语言翻译）。"""
    from asr_transcriber.core.i18n import tr

    if not code:
        return tr("未知")
    return tr(LANGUAGE_NAMES.get(code, code))


def new_task_id() -> str:
    """生成短任务 id。"""
    return uuid.uuid4().hex[:12]


class TaskStatus(StrEnum):
    """任务状态。字段值同时用于 JSON 持久化。"""

    QUEUED = "queued"
    PREPROCESSING = "preprocessing"
    TRANSCRIBING = "transcribing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        from asr_transcriber.core.i18n import tr

        return tr(
            {
                TaskStatus.QUEUED: "排队中",
                TaskStatus.PREPROCESSING: "预处理中",
                TaskStatus.TRANSCRIBING: "转录中",
                TaskStatus.COMPLETED: "已完成",
                TaskStatus.FAILED: "失败",
                TaskStatus.CANCELLED: "已取消",
            }[self]
        )


@dataclass(frozen=True)
class EngineCapabilities:
    """引擎自报能力。GUI 与管道只依赖这份声明，不 import 具体引擎实现。

    Attributes:
        engine_id: 注册表中的唯一 id（一个家族可有多个型号 id）。
        display_name: 界面展示名称。
        family: 引擎家族名（如 ``qwen3``、``whisper``）。
        native_timestamps: 是否原生输出时间戳；False 时需要"对齐角色"补时间轴。
        supported_languages: 支持的规范化语言代码集合；空元组表示未知/不限。
        max_audio_seconds: 单次调用可接受的音频上限（秒）。``None`` 表示无固定上限。
        preferred_chunk_seconds: 为获得进度反馈而建议的切片长度（秒）。管道会在
            音频长于该值时提前切块，使"已处理时长"能按块推进；``None`` 表示不主动切。
        supports_word_timestamps: 原生时间戳是否细到词级。
        is_gpu_accelerated: 当前设备是否使用 GPU（由适配器按运行环境填写）。
        notes: 展示给用户的补充说明。
    """

    engine_id: str
    display_name: str
    family: str
    native_timestamps: bool
    supported_languages: tuple[str, ...] = ()
    max_audio_seconds: float | None = None
    preferred_chunk_seconds: float | None = None
    supports_word_timestamps: bool = False
    is_gpu_accelerated: bool = False
    notes: str = ""

    def supports_language(self, code: str | None) -> bool:
        if code is None or code == "auto":
            return True
        if not self.supported_languages:
            return True
        return code in self.supported_languages

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine_id": self.engine_id,
            "display_name": self.display_name,
            "family": self.family,
            "native_timestamps": self.native_timestamps,
            "supported_languages": list(self.supported_languages),
            "max_audio_seconds": self.max_audio_seconds,
            "supports_word_timestamps": self.supports_word_timestamps,
            "is_gpu_accelerated": self.is_gpu_accelerated,
            "notes": self.notes,
        }


@dataclass
class Word:
    """词/字级时间戳（秒，相对源音频）。"""

    text: str
    start: float
    end: float

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "start": round(self.start, 3), "end": round(self.end, 3)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Word:
        return cls(str(data["text"]), float(data["start"]), float(data["end"]))


@dataclass
class Segment:
    """识别结果中的一段文本，可选带时间轴。"""

    text: str
    start: float | None = None
    end: float | None = None
    words: list[Word] = field(default_factory=list)

    @property
    def has_timing(self) -> bool:
        return self.start is not None and self.end is not None

    @property
    def duration(self) -> float:
        if not self.has_timing():
            return 0.0
        return max(0.0, float(self.end) - float(self.start))

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "start": None if self.start is None else round(self.start, 3),
            "end": None if self.end is None else round(self.end, 3),
            "words": [w.to_dict() for w in self.words],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Segment:
        return cls(
            text=str(data.get("text", "")),
            start=None if data.get("start") is None else float(data["start"]),
            end=None if data.get("end") is None else float(data["end"]),
            words=[Word.from_dict(w) for w in data.get("words", [])],
        )


@dataclass
class TranscriptResult:
    """标准化的转录结果。"""

    segments: list[Segment]
    language: str | None = None
    engine_id: str = ""
    has_timestamps: bool = False
    raw: dict[str, Any] = field(default_factory=dict)

    def text(self) -> str:
        """把片段拼成全文；中文片段之间不加空格。"""
        parts: list[str] = []
        for seg in self.segments:
            t = seg.text.strip()
            if not t:
                continue
            if parts and _needs_space(parts[-1], t):
                parts.append(" ")
            parts.append(t)
        return "".join(parts).strip()

    def char_count(self) -> int:
        """统计有效字数（不含空白）。"""
        return sum(1 for ch in self.text() if not ch.isspace())

    def to_dict(self) -> dict[str, Any]:
        return {
            "segments": [s.to_dict() for s in self.segments],
            "language": self.language,
            "engine_id": self.engine_id,
            "has_timestamps": self.has_timestamps,
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranscriptResult:
        return cls(
            segments=[Segment.from_dict(s) for s in data.get("segments", [])],
            language=data.get("language"),
            engine_id=str(data.get("engine_id", "")),
            has_timestamps=bool(data.get("has_timestamps", False)),
            raw=dict(data.get("raw", {})),
        )


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3000 <= code <= 0x303F
        or 0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0xFF00 <= code <= 0xFFEF
        or 0x3040 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7AF
    )


def _needs_space(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if _is_cjk(left[-1]) or _is_cjk(right[0]):
        return False
    return not left[-1].isspace() and not right[0].isspace()


@dataclass
class AudioClip:
    """交给引擎的一段音频。

    ``offset`` 是该片段在源文件时间轴上的起点，引擎返回的时间戳会加上它。
    """

    path: Path
    offset: float = 0.0
    duration: float = 0.0
    sample_rate: int = 16000

    def shifted(self, seconds: float) -> AudioClip:
        return AudioClip(self.path, self.offset + seconds, self.duration, self.sample_rate)


@dataclass
class TaskRecord:
    """一个转录任务的完整状态（GUI 行、历史、CLI 共用）。"""

    source_path: Path
    engine_id: str
    media_kind: MediaKind = "audio"
    language_mode: LanguageMode = "auto"
    id: str = field(default_factory=new_task_id)
    duration: float = 0.0
    status: TaskStatus = TaskStatus.QUEUED
    progress: float = 0.0
    processed_seconds: float = 0.0
    queued_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    error_detail: str | None = None
    #: 失败时建议一键补装的 extras（依赖缺失时由队列写入）
    recovery_extra: str | None = None
    result: TranscriptResult | None = None
    output_txt: Path | None = None
    output_srt: Path | None = None
    aligner_id: str | None = None
    device_label: str = ""

    # ---- 派生属性 --------------------------------------------------------
    @property
    def file_name(self) -> str:
        return self.source_path.name

    @property
    def elapsed_seconds(self) -> float:
        """运行耗时（开始→结束）；未开始为 0。"""
        if self.started_at is None:
            return 0.0
        end = self.finished_at if self.finished_at is not None else time.time()
        return max(0.0, end - self.started_at)

    @property
    def queued_seconds(self) -> float:
        """排队等待时长（入队→开始）；未开始时持续增长。"""
        end = self.started_at if self.started_at is not None else time.time()
        return max(0.0, end - self.queued_at)

    @property
    def is_terminal(self) -> bool:
        return self.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED)

    @property
    def char_count(self) -> int:
        return self.result.char_count() if self.result else 0

    @property
    def text(self) -> str:
        return self.result.text() if self.result else ""

    def reset_for_retry(self) -> None:
        """重试前把瞬时状态清空，保留 id 与入队信息。"""
        self.status = TaskStatus.QUEUED
        self.progress = 0.0
        self.processed_seconds = 0.0
        self.started_at = None
        self.finished_at = None
        self.error = None
        self.error_detail = None
        self.queued_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source_path": str(self.source_path),
            "engine_id": self.engine_id,
            "media_kind": self.media_kind,
            "language_mode": self.language_mode,
            "duration": round(self.duration, 3),
            "status": self.status.value,
            "progress": round(self.progress, 4),
            "processed_seconds": round(self.processed_seconds, 3),
            "queued_at": self.queued_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "error_detail": self.error_detail,
            "recovery_extra": self.recovery_extra,
            "result": self.result.to_dict() if self.result else None,
            "output_txt": str(self.output_txt) if self.output_txt else None,
            "output_srt": str(self.output_srt) if self.output_srt else None,
            "aligner_id": self.aligner_id,
            "device_label": self.device_label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskRecord:
        result = data.get("result")
        return cls(
            source_path=Path(data["source_path"]),
            engine_id=str(data.get("engine_id", "")),
            media_kind=data.get("media_kind", "audio"),
            language_mode=data.get("language_mode", "auto"),
            id=str(data.get("id") or new_task_id()),
            duration=float(data.get("duration", 0.0) or 0.0),
            status=TaskStatus(str(data.get("status", "completed"))),
            progress=float(data.get("progress", 0.0) or 0.0),
            processed_seconds=float(data.get("processed_seconds", 0.0) or 0.0),
            queued_at=float(data.get("queued_at") or time.time()),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
            error=data.get("error"),
            error_detail=data.get("error_detail"),
            recovery_extra=data.get("recovery_extra"),
            result=TranscriptResult.from_dict(result) if result else None,
            output_txt=Path(data["output_txt"]) if data.get("output_txt") else None,
            output_srt=Path(data["output_srt"]) if data.get("output_srt") else None,
            aligner_id=data.get("aligner_id"),
            device_label=data.get("device_label", ""),
        )
