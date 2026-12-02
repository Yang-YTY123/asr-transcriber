"""清洗、字幕、切块、时间轴估算的单元测试。"""

from __future__ import annotations

import itertools

import pytest

from asr_transcriber.core.models import Segment, Word
from asr_transcriber.pipeline import align, cleanup, vad, writers
from asr_transcriber.pipeline.vad import SpeechSpan


# ---- 清洗 -----------------------------------------------------------------
def test_normalize_removes_zero_width_and_cjk_spaces() -> None:
    raw = "你\u200b好 世 界"
    assert cleanup.normalize_text(raw) == "你好世界"


def test_normalize_restores_chinese_punctuation_but_keeps_english() -> None:
    assert cleanup.normalize_text("你好,世界!你好吗?") == "你好，世界！你好吗？"
    assert cleanup.normalize_text("hello, world! ok?") == "hello, world! ok?"


def test_collapse_repetitions_limits_phrase_loops() -> None:
    text = "谢谢大家" * 4
    collapsed = cleanup.collapse_repetitions(text)
    assert collapsed.count("谢谢大家") <= 2


def test_clean_segments_drops_adjacent_duplicates() -> None:
    segments = [Segment("你好世界"), Segment("你好世界"), Segment("再见")]
    cleaned = cleanup.clean_segments(segments)
    assert [s.text for s in cleaned] == ["你好世界", "再见"]


def test_build_text_one_line_per_segment() -> None:
    assert cleanup.build_text([Segment("第一段"), Segment("第二段")]) == "第一段\n第二段"


# ---- 字幕 -----------------------------------------------------------------
def test_format_timestamp() -> None:
    assert writers.format_timestamp(0) == "00:00:00,000"
    assert writers.format_timestamp(1.5) == "00:00:01,500"
    assert writers.format_timestamp(3661.234) == "01:01:01,234"


def test_build_cues_splits_on_sentence_end() -> None:
    words = [
        Word("你", 0.0, 0.2),
        Word("好", 0.2, 0.4),
        Word("。", 0.4, 0.5),
        Word("再", 0.6, 0.8),
        Word("见", 0.8, 1.0),
        Word("。", 1.0, 1.1),
    ]
    cues = writers.build_cues([Segment("你好。再见。", 0.0, 1.1, words)])
    assert len(cues) == 2
    assert cues[0].text.startswith("你好")
    assert cues[0].end <= cues[1].start


def test_build_cues_respects_max_chars() -> None:
    words = [Word("字", i * 0.1, i * 0.1 + 0.1) for i in range(60)]
    cues = writers.build_cues([Segment("字" * 60, 0.0, 6.0, words)], max_chars=10)
    assert len(cues) >= 6
    assert all(len(cue.text) <= 12 for cue in cues)


def test_build_cues_without_timestamps_returns_empty() -> None:
    assert writers.build_cues([Segment("没有时间轴")]) == []


def test_build_cues_from_segment_timing_splits_text() -> None:
    cues = writers.build_cues([Segment("第一句。第二句。第三句。", 0.0, 6.0)], max_chars=5)
    assert len(cues) == 3
    assert all(cue.end > cue.start for cue in cues)


def test_render_srt_structure() -> None:
    cues = [writers.Cue(0.0, 1.0, "你好"), writers.Cue(1.0, 2.5, "世界")]
    text = writers.render_srt(cues)
    assert text.startswith("1\n00:00:00,000 --> 00:00:01,000\n你好")
    assert "2\n00:00:01,000 --> 00:00:02,500\n世界" in text


# ---- VAD 切块 -------------------------------------------------------------
def test_plan_chunks_short_audio_single_chunk() -> None:
    chunks = vad.plan_chunks([SpeechSpan(0, 10)], 10, max_seconds=60)
    assert chunks == [SpeechSpan(0.0, 10.0)]


def test_plan_chunks_covers_whole_audio_and_respects_limit() -> None:
    spans = [SpeechSpan(i, i + 1.5) for i in range(0, 200, 3)]
    chunks = vad.plan_chunks(spans, 200, max_seconds=60)
    assert chunks[0].start == 0
    assert chunks[-1].end == pytest.approx(200)
    for chunk in chunks:
        assert chunk.duration <= 60.1
    for previous, nxt in itertools.pairwise(chunks):
        assert previous.end == pytest.approx(nxt.start)


def test_plan_chunks_prefers_silence_boundary() -> None:
    spans = [SpeechSpan(0, 10), SpeechSpan(12, 20), SpeechSpan(25, 40)]
    chunks = vad.plan_chunks(spans, 40, max_seconds=30)
    # 切口应落在 20~25 的静音区内，而不是硬切在 30s 处
    assert any(22.0 <= chunk.end <= 25.0 for chunk in chunks)


# ---- 时间轴估算 -----------------------------------------------------------
def test_tokenize_mixed_language() -> None:
    tokens = align.tokenize("下午两点开 meeting")
    assert "下" in tokens
    assert any("meeting" in token for token in tokens)


def test_estimate_words_monotonic_and_bounded() -> None:
    words = align.estimate_words("你好，world！", 10.0, 14.0)
    assert words
    assert words[0].start == pytest.approx(10.0)
    assert words[-1].end <= 14.01
    for previous, nxt in itertools.pairwise(words):
        assert nxt.start >= previous.end - 1e-6


def test_sentence_break() -> None:
    assert align.sentence_break("。")
    assert not align.sentence_break("你")
