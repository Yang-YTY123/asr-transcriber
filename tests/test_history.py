"""历史记录持久化测试。"""

from __future__ import annotations

from pathlib import Path

from asr_transcriber.core.models import Segment, TaskRecord, TaskStatus, TranscriptResult
from asr_transcriber.services.history import HistoryStore


def _completed_task(tmp_path: Path) -> TaskRecord:
    task = TaskRecord(source_path=tmp_path / "会议.mp3", engine_id="qwen3-asr-1.7b")
    task.status = TaskStatus.COMPLETED
    task.duration = 12.0
    task.started_at = task.queued_at + 2
    task.finished_at = task.started_at + 8
    task.result = TranscriptResult(
        segments=[Segment("你好，这是历史记录测试。")],
        language="zh",
        engine_id="qwen3-asr-1.7b",
        has_timestamps=True,
        raw={"srt_text": "1\n00:00:00,000 --> 00:00:02,000\n你好\n"},
    )
    task.output_txt = tmp_path / "会议.txt"
    task.output_srt = tmp_path / "会议.srt"
    return task


def test_history_add_and_reload(tmp_path: Path) -> None:
    store = HistoryStore(path=tmp_path / "history.json")
    task = _completed_task(tmp_path)
    entry = store.add_task(task)
    assert entry.char_count > 0
    assert entry.srt_text.startswith("1\n00:00:00")

    reloaded = HistoryStore(path=tmp_path / "history.json")
    assert len(reloaded) == 1
    restored = reloaded.get(task.id)
    assert restored is not None
    assert restored.text == task.text
    assert restored.output_txt == str(task.output_txt)


def test_history_delete(tmp_path: Path) -> None:
    store = HistoryStore(path=tmp_path / "history.json")
    task = _completed_task(tmp_path)
    store.add_task(task)
    assert store.delete(task.id)
    assert not store.delete(task.id)
    assert len(store) == 0


def test_history_orders_newest_first(tmp_path: Path) -> None:
    store = HistoryStore(path=tmp_path / "history.json")
    first = _completed_task(tmp_path)
    first.finished_at = 1000.0
    first.id = "old"
    store.add_task(first)
    second = _completed_task(tmp_path)
    second.finished_at = 2000.0
    second.id = "new"
    store.add_task(second)
    assert [entry.id for entry in store.entries()] == ["new", "old"]


def test_history_survives_corrupt_file(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")
    store = HistoryStore(path=path)
    assert len(store) == 0
