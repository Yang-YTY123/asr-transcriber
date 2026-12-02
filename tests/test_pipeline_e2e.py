"""端到端管道测试：用假引擎验证"抽轨 → 切块 → 识别 → 对齐 → 清洗 → 写文件"编排。

真实模型的端到端测试见 ``scripts/selftest_e2e.py``（需下载权重）。
"""

from __future__ import annotations

from pathlib import Path

from asr_transcriber.core.device import CPU_PROFILE
from asr_transcriber.core.models import (
    AudioClip,
    EngineCapabilities,
    Segment,
    TranscriptResult,
    Word,
)
from asr_transcriber.engines.base import AsrEngine, EngineContext, EngineSpec
from asr_transcriber.pipeline.events import ProgressEvent
from asr_transcriber.pipeline.runner import PipelineOptions, TranscriptionPipeline
from asr_transcriber.pipeline.vad import SpeechSpan


class FakeEngine(AsrEngine):
    family = "fake"
    extra = "qwen"
    required_modules = ()

    def __init__(self, spec: EngineSpec, context: EngineContext, max_seconds: float | None = 90.0) -> None:
        super().__init__(spec, context)
        self.calls: list[float] = []
        self._max_seconds = max_seconds

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine_id=self.spec.engine_id,
            display_name=self.spec.display_name,
            family="fake",
            native_timestamps=False,
            supported_languages=("zh", "en", "ja"),
            max_audio_seconds=self._max_seconds,
        )

    def _ensure_loaded(self) -> None:
        return

    def transcribe(self, audio, lang=None, *, want_timestamps=False, progress=None):  # type: ignore[no-untyped-def]
        self.calls.append(audio.offset)
        text = f"第{int(audio.offset)}段：你好，这是端到端测试。"
        return TranscriptResult(
            segments=[Segment(text)],
            language="zh",
            engine_id=self.spec.engine_id,
            has_timestamps=False,
        )


class FakeAligner:
    """实现对齐角色协议：按字符均分片段时长。"""

    def __init__(self) -> None:
        self.calls = 0

    def capabilities(self):  # type: ignore[no-untyped-def]
        from asr_transcriber.roles.base import AlignerCapabilities

        return AlignerCapabilities(
            aligner_id="fake-aligner",
            display_name="Fake Aligner",
            languages=("zh", "en"),
            max_audio_seconds=300.0,
        )

    def load(self) -> None:
        return

    def unload(self) -> None:
        return

    def align(self, audio: AudioClip, text: str, language: str | None = None) -> list[Word]:
        self.calls += 1
        chars = [char for char in text if not char.isspace()]
        if not chars:
            return []
        step = max(0.05, (audio.duration or 1.0) / len(chars))
        return [
            Word(char, audio.offset + index * step, audio.offset + (index + 1) * step)
            for index, char in enumerate(chars)
        ]


def _make_engine(tmp_path: Path, max_seconds: float | None = 90.0) -> FakeEngine:
    spec = EngineSpec(
        engine_id="fake-e2e",
        display_name="Fake Engine",
        family="fake",
        adapter="fake",
        model_id="fake/model",
        extra="qwen",
    )
    context = EngineContext(device=CPU_PROFILE, model_dir=tmp_path / "models")
    return FakeEngine(spec, context, max_seconds)


def _run(tmp_path: Path, engine, aligner, *, want_srt=True, source: Path):  # type: ignore[no-untyped-def]
    events: list[ProgressEvent] = []
    pipeline = TranscriptionPipeline(
        engine,
        aligner,
        PipelineOptions(
            language_mode="auto",
            want_srt=want_srt,
            output_dir=tmp_path / "out",
        ),
        on_progress=events.append,
    )
    return pipeline.run(source), events


def test_pipeline_with_aligner_writes_txt_and_srt(tmp_path: Path, sample_wav: Path) -> None:
    engine = _make_engine(tmp_path)
    aligner = FakeAligner()
    result, events = _run(tmp_path, engine, aligner, source=sample_wav)

    assert "端到端测试" in result.text
    assert result.language == "zh"
    assert result.output_txt.exists()
    assert result.output_srt is not None and result.output_srt.exists()
    assert result.cues
    assert result.estimated_timestamps is False
    assert aligner.calls >= 1

    srt = result.output_srt.read_text(encoding="utf-8")
    assert "-->" in srt and srt.startswith("1\n")

    fractions = [event.fraction for event in events]
    assert fractions == sorted(fractions)
    assert fractions[-1] == 1.0
    stages = {event.stage for event in events}
    assert {"extract", "infer", "align", "write"} <= stages


def test_pipeline_without_aligner_falls_back_to_estimated_timeline(
    tmp_path: Path, sample_wav: Path
) -> None:
    engine = _make_engine(tmp_path)
    result, _ = _run(tmp_path, engine, None, source=sample_wav)
    assert result.estimated_timestamps is True
    assert result.cues
    assert any("估算" in note for note in result.notes)


def test_pipeline_without_srt_skips_alignment(tmp_path: Path, sample_wav: Path) -> None:
    engine = _make_engine(tmp_path)
    aligner = FakeAligner()
    result, events = _run(tmp_path, engine, aligner, want_srt=False, source=sample_wav)
    assert result.output_srt is None
    assert result.cues == []
    assert aligner.calls == 0
    assert not any(event.stage == "align" for event in events)


def test_pipeline_video_extracts_audio_track(tmp_path: Path, sample_mp4: Path) -> None:
    engine = _make_engine(tmp_path)
    result, _ = _run(tmp_path, engine, FakeAligner(), source=sample_mp4)
    assert result.media_kind == "video"
    assert result.output_txt.exists()


def test_pipeline_chunks_long_audio(tmp_path: Path, sample_wav: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    engine = _make_engine(tmp_path, max_seconds=1.5)
    monkeypatch.setattr(
        "asr_transcriber.pipeline.vad.detect_speech",
        lambda wav_path, device=None: [SpeechSpan(0, 1.4), SpeechSpan(1.6, 3.0)],
    )
    result, _ = _run(tmp_path, engine, FakeAligner(), source=sample_wav)
    assert len(engine.calls) >= 2
    assert len(result.segments) >= 2


def test_pipeline_uses_unique_output_names(tmp_path: Path, sample_wav: Path) -> None:
    engine = _make_engine(tmp_path)
    first, _ = _run(tmp_path, engine, FakeAligner(), source=sample_wav)
    second, _ = _run(tmp_path, engine, FakeAligner(), source=sample_wav)
    assert first.output_txt != second.output_txt
    assert second.output_txt.exists()
