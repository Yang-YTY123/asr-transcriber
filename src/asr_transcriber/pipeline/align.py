"""对齐打轴阶段（可选）。

只有在"需要 SRT"且"引擎没有原生时间戳"时才启用。对齐器是独立角色，
本模块通过 :class:`AlignerProtocol` 调用它，不关心背后是哪家模型。
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from asr_transcriber.core.errors import TaskCancelled
from asr_transcriber.core.models import Segment, Word
from asr_transcriber.pipeline.recognize import RecognizedPiece
from asr_transcriber.roles.base import AlignerProtocol

log = logging.getLogger(__name__)

AlignCallback = Callable[[int, int, str], None]

_CJK_RANGES = (
    (0x2E80, 0x9FFF),
    (0xF900, 0xFAFF),
    (0xFF00, 0xFFEF),
    (0x3040, 0x30FF),
    (0xAC00, 0xD7AF),
)


@dataclass
class AlignedOutcome:
    segments: list[Segment] = field(default_factory=list)
    aligner_id: str | None = None
    estimated: bool = False
    notes: list[str] = field(default_factory=list)


def run(
    pieces: list[RecognizedPiece],
    aligner: AlignerProtocol | None,
    *,
    language: str | None,
    on_progress: AlignCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> AlignedOutcome:
    """为每条片段补时间轴；失败时退化为按字数估算。"""
    outcome = AlignedOutcome()
    caps = None
    if aligner is not None:
        try:
            caps = aligner.capabilities()
            outcome.aligner_id = caps.aligner_id
        except Exception as exc:  # pragma: no cover
            log.warning("读取对齐器能力失败：%s", exc)
            aligner = None

    total = len(pieces)
    for index, piece in enumerate(pieces):
        if cancel_event is not None and cancel_event.is_set():
            raise TaskCancelled()

        segment = piece.segment
        text = segment.text.strip()
        if not text:
            continue

        if segment.words and segment.has_timing:
            # 引擎原生时间戳（如 Whisper），无需对齐
            outcome.segments.append(segment)
        else:
            words: list[Word] = []
            if aligner is not None and caps is not None and caps.supports_language(language):
                too_long = caps.max_audio_seconds is not None and piece.clip.duration > caps.max_audio_seconds
                if too_long:
                    outcome.notes.append("片段超出对齐器上限，使用估算时间轴")
                else:
                    try:
                        words = aligner.align(piece.clip, text, language)
                    except Exception as exc:
                        log.warning("对齐失败，改用估算时间轴：%s", exc)
                        outcome.notes.append(f"对齐失败：{exc}")
            if words:
                start = words[0].start
                end = max(words[-1].end, start + 0.2)
                outcome.segments.append(Segment(text=text, start=start, end=end, words=words))
            else:
                start = piece.clip.offset
                end = start + (piece.clip.duration or _estimate_duration(text))
                estimated_words = estimate_words(text, start, end)
                outcome.segments.append(
                    Segment(
                        text=text,
                        start=estimated_words[0].start if estimated_words else start,
                        end=estimated_words[-1].end if estimated_words else end,
                        words=estimated_words,
                    )
                )
                outcome.estimated = True

        if on_progress is not None:
            on_progress(index + 1, total, "对齐中")

    if outcome.estimated:
        outcome.notes.append("部分片段使用按字数估算的时间轴，SRT 时间仅供参考")
    return outcome


def _estimate_duration(text: str) -> float:
    """按中文约 4 字/秒、英文约 2.5 词/秒粗略估计。"""
    return max(0.5, len(text) / 4.0)


def estimate_words(text: str, start: float, end: float) -> list[Word]:
    """把一段文本按字符/单词权重分配时间，生成粗略时间轴。"""
    tokens = tokenize(text)
    if not tokens:
        return []
    span = max(0.2, end - start)
    weights = [max(1.0, len(token) * 0.6) if not _is_cjk(token[0]) else 1.0 for token in tokens]
    if not any(_is_cjk(token[0]) for token in tokens):
        weights = [max(1.0, len(token)) for token in tokens]
    total_weight = sum(weights)
    words: list[Word] = []
    cursor = start
    for token, weight in zip(tokens, weights, strict=False):
        duration = span * (weight / total_weight)
        words.append(Word(token, cursor, cursor + duration))
        cursor += duration
    if words:
        words[-1] = Word(words[-1].text, words[-1].start, max(words[-1].end, start + 0.2))
    return words


def tokenize(text: str) -> list[str]:
    """中英混排分词：CJK 逐字，拉丁字母/数字按词，标点附到前一个 token。"""
    tokens: list[str] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer:
            tokens.append(buffer)
            buffer = ""

    for char in text:
        if char.isspace():
            flush()
            continue
        if _is_cjk(char):
            flush()
            tokens.append(char)
            continue
        if char in "，。！？；：、,.!?;:\"'“”‘’（）()《》[]…—":
            if buffer:
                buffer += char
                flush()
            elif tokens:
                tokens[-1] += char
            else:
                tokens.append(char)
            continue
        buffer += char
    flush()
    return [token for token in tokens if token.strip()]


def _is_cjk(char: str) -> bool:
    if not char:
        return False
    code = ord(char)
    return any(low <= code <= high for low, high in _CJK_RANGES) or unicodedata.east_asian_width(char) in ("W", "F")


def sentence_break(char: str) -> bool:
    return char in "。！？；…!?;."


__all__ = [
    "AlignedOutcome",
    "estimate_words",
    "run",
    "sentence_break",
    "tokenize",
]

_UNUSED_RE = re.compile(r"^$")
