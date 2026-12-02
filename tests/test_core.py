"""核心模型 / 配置 / 路径的单元测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from asr_transcriber.core import paths
from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.models import (
    Segment,
    TaskRecord,
    TaskStatus,
    TranscriptResult,
    Word,
    language_display,
)


def test_config_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "config.json"
    config = AppConfig(engine_id="faster-whisper-large-v3-turbo", language_mode="en", srt_enabled=False)
    config.save(target)
    loaded = AppConfig.load(target)
    assert loaded.engine_id == config.engine_id
    assert loaded.language_mode == "en"
    assert loaded.srt_enabled is False


def test_config_sanitizes_invalid_values(tmp_path: Path) -> None:
    target = tmp_path / "config.json"
    target.write_text(
        json.dumps({"language_mode": "klingon", "theme": "neon", "max_segment_chars": 9999}),
        encoding="utf-8",
    )
    config = AppConfig.load(target)
    assert config.language_mode == "auto"
    assert config.theme == "dark"
    assert config.max_segment_chars == 42


def test_config_missing_file_returns_defaults(tmp_path: Path) -> None:
    config = AppConfig.load(tmp_path / "nope.json")
    assert config.engine_id == "qwen3-asr-1.7b"
    assert config.first_run_done is False


def test_output_dir_follows_env_override(isolated_home: Path) -> None:
    config = AppConfig()
    assert paths.is_subpath(config.resolved_output_dir(), Path(str(isolated_home)).parent)


def test_paths_are_derived_not_hardcoded() -> None:
    home = paths.app_home()
    assert str(home) == os.environ["ASR_TRANSCRIBER_HOME"]
    assert paths.log_dir().parent == home
    assert paths.history_path().parent == home


def test_app_home_default_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ASR_TRANSCRIBER_HOME", raising=False)
    assert "asr-transcriber" in str(paths.app_home()).lower()


def test_task_record_elapsed_and_queue_time() -> None:
    task = TaskRecord(source_path=Path("a.mp3"), engine_id="qwen3-asr-1.7b")
    task.started_at = task.queued_at + 5
    task.finished_at = task.started_at + 10
    assert task.elapsed_seconds == pytest.approx(10, abs=0.01)
    assert task.queued_seconds == pytest.approx(5, abs=0.01)
    assert not task.is_terminal


def test_task_serialization_roundtrip() -> None:
    task = TaskRecord(source_path=Path("demo.mp4"), engine_id="qwen3-asr-1.7b", media_kind="video")
    task.status = TaskStatus.COMPLETED
    task.result = TranscriptResult(
        segments=[Segment("你好，世界。", start=0.0, end=1.5, words=[Word("你", 0.0, 0.4)])],
        language="zh",
        engine_id="qwen3-asr-1.7b",
        has_timestamps=True,
    )
    restored = TaskRecord.from_dict(task.to_dict())
    assert restored.id == task.id
    assert restored.media_kind == "video"
    assert restored.status == TaskStatus.COMPLETED
    assert restored.result is not None
    assert restored.result.segments[0].words[0].text == "你"
    assert restored.text == "你好，世界。"


def test_result_text_joins_chinese_without_spaces() -> None:
    result = TranscriptResult(segments=[Segment("你好"), Segment("世界")])
    assert result.text() == "你好世界"


def test_result_text_joins_english_with_spaces() -> None:
    result = TranscriptResult(segments=[Segment("hello"), Segment("world")])
    assert result.text() == "hello world"


def test_language_display() -> None:
    assert language_display("zh") == "中文"
    assert language_display(None) == "未知"
    assert language_display("xx") == "xx"
