"""核心包：与具体模型无关的基础设施。"""

from asr_transcriber.core.models import (
    AudioClip,
    EngineCapabilities,
    MediaKind,
    Segment,
    TaskRecord,
    TaskStatus,
    TranscriptResult,
    Word,
)

__all__ = [
    "AudioClip",
    "EngineCapabilities",
    "MediaKind",
    "Segment",
    "TaskRecord",
    "TaskStatus",
    "TranscriptResult",
    "Word",
]
