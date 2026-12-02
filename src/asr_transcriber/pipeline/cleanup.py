"""清洗输出阶段：去重复、去幻觉循环、合并片段、生成全文。"""

from __future__ import annotations

import logging
import re
import unicodedata

from asr_transcriber.core.models import Segment, Word

log = logging.getLogger(__name__)

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"), None)
_CJK_SPACE = re.compile(r"(?<=[\u3400-\u9fff\u3040-\u30ff])\s+(?=[\u3400-\u9fff\u3040-\u30ff])")
# NFKC 会把全角标点折成半角，中文语境下再还原成中文标点，避免“你好,世界”这类别扭输出。
_CJK_PUNCT_BEFORE = re.compile(r"(?<=[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af])([,!?;:])")
_ASCII_TO_CJK_PUNCT = {",": "，", "!": "！", "?": "？", ";": "；", ":": "："}
_REPEAT_PUNCT = re.compile(r"([。！？，、；：,.!?;:])\1{2,}")
_REPEAT_PHRASE = re.compile(r"([\u4e00-\u9fffA-Za-z0-9，。！？、：；,.!?'\" ]{2,30}?)\1{2,}")
_SPACES = re.compile(r"[ \t]{2,}")


def localize_punctuation(text: str) -> str:
    """把紧跟中文之后的半角标点还原成全角，英文上下文保持不变。"""
    return _CJK_PUNCT_BEFORE.sub(lambda m: _ASCII_TO_CJK_PUNCT[m.group(1)], text)


def normalize_text(text: str) -> str:
    """去掉零宽字符、多余空白，统一标点空白。"""
    text = unicodedata.normalize("NFKC", text or "").translate(_ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CJK_SPACE.sub("", text)
    text = _SPACES.sub(" ", text)
    return localize_punctuation(text).strip()


def collapse_repetitions(text: str) -> str:
    """抑制 ASR 常见的复读幻觉（同一短语连续 3 次以上）。"""
    if not text:
        return ""
    collapsed = _REPEAT_PHRASE.sub(r"\1\1", text)
    collapsed = _REPEAT_PUNCT.sub(r"\1", collapsed)
    return collapsed.strip()


def clean_words(words: list[Word]) -> list[Word]:
    """清洗词级时间轴：去掉重复词与空词。"""
    cleaned: list[Word] = []
    repeat_count = 0
    for word in words:
        text = normalize_text(word.text)
        if not text:
            continue
        if cleaned and text == cleaned[-1].text:
            repeat_count += 1
            if repeat_count >= 2:
                # 保留两次，第三次起丢弃
                cleaned[-1] = Word(cleaned[-1].text, cleaned[-1].start, word.end)
                continue
        else:
            repeat_count = 0
        cleaned.append(Word(text, word.start, max(word.end, word.start + 0.01)))
    return cleaned


def clean_segments(segments: list[Segment]) -> list[Segment]:
    """逐段清洗，并去掉与上一段完全重复的内容。"""
    cleaned: list[Segment] = []
    for segment in segments:
        text = collapse_repetitions(normalize_text(segment.text))
        if not text:
            continue
        if cleaned and text == collapse_repetitions(normalize_text(cleaned[-1].text)):
            log.debug("丢弃重复片段：%s", text[:30])
            continue
        words = clean_words(segment.words) if segment.words else []
        if segment.has_timing:
            start, end = segment.start, segment.end
            if words:
                start = min(float(start), words[0].start) if start is not None else words[0].start
                end = max(float(end), words[-1].end) if end is not None else words[-1].end
            cleaned.append(Segment(text=text, start=start, end=end, words=words))
        else:
            cleaned.append(Segment(text=text))
    return cleaned


def build_text(segments: list[Segment]) -> str:
    """每段一行，空行分隔较长内容，保证纯文本可读。"""
    lines = [segment.text.strip() for segment in segments if segment.text.strip()]
    return "\n".join(lines).strip()


def text_char_count(text: str) -> int:
    return sum(1 for char in text if not char.isspace())
