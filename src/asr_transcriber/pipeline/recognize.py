"""ASR 识别阶段：按块调用引擎，收集标准化片段。

该模块不认识任何模型，只依赖 :class:`AsrEngine` 接口。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from asr_transcriber.core.errors import TaskCancelled
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.models import AudioClip, Segment
from asr_transcriber.engines.base import AsrEngine
from asr_transcriber.pipeline import wavio
from asr_transcriber.pipeline.vad import SpeechSpan

log = logging.getLogger(__name__)

ChunkCallback = Callable[[float, float, str], None]


@dataclass
class RecognizedPiece:
    """一块音频的识别结果，保留音频位置以便后续对齐。"""

    clip: AudioClip
    segment: Segment
    index: int


@dataclass
class RecognitionOutcome:
    pieces: list[RecognizedPiece] = field(default_factory=list)
    language: str | None = None
    engine_id: str = ""
    native_timestamps: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def has_timestamps(self) -> bool:
        return any(piece.segment.has_timing for piece in self.pieces)


def run(
    engine: AsrEngine,
    wav_path: Path,
    chunks: list[SpeechSpan],
    *,
    language: str | None,
    temp_dir: Path,
    want_timestamps: bool,
    on_chunk: ChunkCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> RecognitionOutcome:
    """依次识别每个块，``on_chunk`` 回报真实已处理秒数。"""
    outcome = RecognitionOutcome(engine_id=engine.spec.engine_id)
    total = sum(chunk.duration for chunk in chunks)
    processed = 0.0
    whole_file = (
        len(chunks) == 1
        and abs(chunks[0].start) < 0.001
        and abs(chunks[0].end - total) < 0.5
    )

    for index, chunk in enumerate(chunks):
        if cancel_event is not None and cancel_event.is_set():
            raise TaskCancelled()

        clip_path = wav_path
        if not whole_file:
            clip_path = temp_dir / f"chunk_{index:03d}.wav"
            wavio.slice_wav(wav_path, clip_path, chunk.start, chunk.end)
        clip = AudioClip(path=clip_path, offset=chunk.start, duration=chunk.duration)
        chunk_start = chunk.start
        chunk_duration = chunk.duration
        chunk_label = tr("正在识别第 {arg}/{arg2} 块", arg=index + 1, arg2=len(chunks))

        def forward_progress(
            seconds: float,
            message: str = "",
            _start: float = chunk_start,
            _duration: float = chunk_duration,
            _label: str = chunk_label,
        ) -> None:
            """把引擎块内进度换算成全局进度（引擎可能按段回调多次）。"""
            if on_chunk is None:
                return
            local = max(0.0, min(float(seconds), _duration))
            on_chunk(min(total, _start + local), total, message or _label)

        result = engine.transcribe(
            clip,
            language,
            want_timestamps=want_timestamps,
            progress=forward_progress,
        )
        for segment in result.segments:
            if segment.text.strip():
                outcome.pieces.append(RecognizedPiece(clip=clip, segment=segment, index=index))
        if outcome.language is None and result.language:
            outcome.language = result.language
        note = result.raw.get("runtime_note") if isinstance(result.raw, dict) else None
        if note:
            outcome.notes.append(str(note))

        processed += chunk.duration
        if on_chunk is not None:
            on_chunk(processed, total, tr("第 {arg}/{arg2} 块", arg=index + 1, arg2=len(chunks)))
        log.info(
            tr(tr("识别完成第 %d/%d 块：%.1fs 音频，%d 条片段")),
            index + 1,
            len(chunks),
            chunk.duration,
            len(result.segments),
        )

    outcome.native_timestamps = all(
        piece.segment.has_timing for piece in outcome.pieces
    ) and bool(outcome.pieces)
    return outcome
