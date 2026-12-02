"""输出阶段：把片段组织成字幕块，写 txt / srt。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from asr_transcriber.core.models import Segment, Word

log = logging.getLogger(__name__)

_SENTENCE_END = "。！？!?；;…."
_CLAUSE_END = "，,、：:"
_MIN_CUE_DURATION = 0.4


@dataclass(frozen=True)
class Cue:
    """一条字幕。"""

    start: float
    end: float
    text: str

    def to_srt(self, index: int) -> str:
        return f"{index}\n{format_timestamp(self.start)} --> {format_timestamp(self.end)}\n{self.text}\n"


def format_timestamp(seconds: float) -> str:
    """秒 → ``HH:MM:SS,mmm``。"""
    seconds = max(0.0, float(seconds))
    total_ms = round(seconds * 1000)
    hours, rem = divmod(total_ms, 3600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_cues(
    segments: list[Segment],
    *,
    max_chars: int = 42,
    max_duration: float = 8.0,
) -> list[Cue]:
    """把带时间轴的片段转成字幕块。

    有词级时间轴时按标点/长度/时长切分；只有段落时间时按标点与字数比例切分。
    完全没有时间轴的片段会被跳过（此时 SRT 无法生成）。
    """
    cues: list[Cue] = []
    for segment in segments:
        if not segment.text.strip():
            continue
        if segment.words:
            cues.extend(_cues_from_words(segment.words, max_chars, max_duration))
        elif segment.has_timing:
            cues.extend(
                _cues_from_timing(
                    segment.text,
                    float(segment.start),
                    float(segment.end),
                    max_chars,
                )
            )
    return _sanitize(cues)


def _cues_from_words(words: list[Word], max_chars: int, max_duration: float) -> list[Cue]:
    cues: list[Cue] = []
    bucket: list[Word] = []
    chars = 0

    def flush() -> None:
        nonlocal bucket, chars
        if not bucket:
            return
        text = _join_words(bucket)
        if text:
            cues.append(Cue(bucket[0].start, max(bucket[-1].end, bucket[0].start + _MIN_CUE_DURATION), text))
        bucket = []
        chars = 0

    for word in words:
        token = word.text.strip()
        if not token:
            continue
        projected = chars + len(token)
        if bucket:
            duration = word.end - bucket[0].start
            boundary = bucket[-1].text.strip().endswith(tuple(_SENTENCE_END)) or (
                bucket[-1].text.strip().endswith(tuple(_CLAUSE_END)) and duration >= 2.5
            )
            if projected > max_chars or duration > max_duration or boundary:
                flush()
        bucket.append(word)
        chars += len(token)
    flush()
    return cues


def _join_words(words: list[Word]) -> str:
    text = ""
    for word in words:
        token = word.text.strip()
        if not token:
            continue
        if text and _needs_space(text[-1], token[0]):
            text += " "
        text += token
    return re.sub(r"\s{2,}", " ", text).strip()


def _needs_space(left: str, right: str) -> bool:
    def cjk(char: str) -> bool:
        code = ord(char)
        return (
            0x3000 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
            or 0x3040 <= code <= 0x30FF
            or 0xAC00 <= code <= 0xD7AF
        )

    if cjk(left) or cjk(right):
        return False
    return not left.isspace() and not right.isspace()


def _cues_from_timing(text: str, start: float, end: float, max_chars: int) -> list[Cue]:
    pieces = _split_text(text, max_chars)
    if not pieces:
        return []
    total_chars = sum(max(1, len(piece)) for piece in pieces)
    span = max(0.2, end - start)
    cues: list[Cue] = []
    cursor = start
    for piece in pieces:
        share = span * (max(1, len(piece)) / total_chars)
        cues.append(Cue(cursor, cursor + max(_MIN_CUE_DURATION, share), piece))
        cursor += share
    return cues


def _split_text(text: str, max_chars: int) -> list[str]:
    """优先按句末标点切，其次按逗号，最后硬切。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = re.findall(r"[^。！？!?；;…]+[。！？!?；;…]*", text)
    pieces: list[str] = []
    buffer = ""
    for sentence in sentences:
        if len(buffer) + len(sentence) <= max_chars:
            buffer += sentence
            continue
        if buffer:
            pieces.append(buffer)
            buffer = ""
        if len(sentence) <= max_chars:
            buffer = sentence
        else:
            pieces.extend(_hard_split(sentence, max_chars))
    if buffer:
        pieces.append(buffer)
    return [piece.strip() for piece in pieces if piece.strip()]


def _hard_split(text: str, max_chars: int) -> list[str]:
    parts: list[str] = []
    for chunk in re.split(r"(?<=[，,、：:])", text):
        while len(chunk) > max_chars:
            parts.append(chunk[:max_chars])
            chunk = chunk[max_chars:]
        if chunk:
            parts.append(chunk)
    return parts


def _sanitize(cues: list[Cue]) -> list[Cue]:
    cleaned: list[Cue] = []
    for cue in cues:
        start = max(0.0, float(cue.start))
        end = max(start + 0.05, float(cue.end))
        text = re.sub(r"\s+", " ", cue.text).strip()
        if not text:
            continue
        if cleaned and start < cleaned[-1].start:
            start = cleaned[-1].start
            end = max(start + 0.05, end)
        cleaned.append(Cue(start, end, text))
    # 去掉与上一条完全相同的字幕
    deduped: list[Cue] = []
    for cue in cleaned:
        if deduped and cue.text == deduped[-1].text and abs(cue.start - deduped[-1].start) < 0.5:
            continue
        deduped.append(cue)
    return deduped


def render_srt(cues: list[Cue]) -> str:
    return "\n".join(cue.to_srt(index + 1) for index, cue in enumerate(cues))


def write_srt(path: Path, cues: list[Cue]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_srt(cues), encoding="utf-8")
    log.info("已写入 SRT：%s（%d 条字幕）", path, len(cues))
    return path


def write_txt(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig：让旧版记事本也能正确识别中文
    path.write_text(text, encoding="utf-8-sig")
    log.info("已写入 TXT：%s（%d 字）", path, len(text))
    return path
