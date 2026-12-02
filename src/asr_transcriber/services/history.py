"""历史记录：JSON 持久化所有完成任务（含全文快照，可脱离输出文件重建）。"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from asr_transcriber.core import paths
from asr_transcriber.core.config import _atomic_write_json
from asr_transcriber.core.models import TaskRecord

log = logging.getLogger(__name__)


@dataclass
class HistoryEntry:
    """一条历史记录。``text`` 是完整结果快照，用于输出文件丢失后重新导出。"""

    id: str
    source_path: str
    file_name: str
    media_kind: str
    engine_id: str
    language: str | None
    duration: float
    char_count: int
    queued_at: float
    started_at: float | None
    finished_at: float | None
    elapsed_seconds: float
    output_txt: str | None
    output_srt: str | None
    text: str
    aligner_id: str | None = None
    estimated_timestamps: bool = False
    notes: list[str] = field(default_factory=list)
    #: SRT 文本快照，便于输出文件丢失后重新导出时间轴
    srt_text: str = ""

    @property
    def queued_seconds(self) -> float:
        end = self.started_at if self.started_at is not None else (self.finished_at or self.queued_at)
        return max(0.0, end - self.queued_at)

    @property
    def output_name(self) -> str:
        """历史列表展示名：优先用输出 txt 的文件名（与磁盘一致），没有则退回源文件名。"""
        if self.output_txt:
            return Path(self.output_txt).name
        return self.file_name

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "source_path": self.source_path,
            "file_name": self.file_name,
            "media_kind": self.media_kind,
            "engine_id": self.engine_id,
            "language": self.language,
            "duration": round(self.duration, 3),
            "char_count": self.char_count,
            "queued_at": self.queued_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "output_txt": self.output_txt,
            "output_srt": self.output_srt,
            "text": self.text,
            "aligner_id": self.aligner_id,
            "estimated_timestamps": self.estimated_timestamps,
            "notes": self.notes,
            "srt_text": self.srt_text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> HistoryEntry:
        return cls(
            id=str(data.get("id") or ""),
            source_path=str(data.get("source_path") or ""),
            file_name=str(data.get("file_name") or Path(str(data.get("source_path") or "")).name),
            media_kind=str(data.get("media_kind") or "audio"),
            engine_id=str(data.get("engine_id") or ""),
            language=data.get("language"),  # type: ignore[arg-type]
            duration=float(data.get("duration") or 0.0),
            char_count=int(data.get("char_count") or 0),
            queued_at=float(data.get("queued_at") or 0.0),
            started_at=data.get("started_at"),  # type: ignore[arg-type]
            finished_at=data.get("finished_at"),  # type: ignore[arg-type]
            elapsed_seconds=float(data.get("elapsed_seconds") or 0.0),
            output_txt=data.get("output_txt"),  # type: ignore[arg-type]
            output_srt=data.get("output_srt"),  # type: ignore[arg-type]
            text=str(data.get("text") or ""),
            aligner_id=data.get("aligner_id"),  # type: ignore[arg-type]
            estimated_timestamps=bool(data.get("estimated_timestamps")),
            notes=list(data.get("notes") or []),  # type: ignore[arg-type]
            srt_text=str(data.get("srt_text") or ""),
        )

    @classmethod
    def from_task(cls, task: TaskRecord, text: str) -> HistoryEntry:
        return cls(
            id=task.id,
            source_path=str(task.source_path),
            file_name=task.file_name,
            media_kind=task.media_kind,
            engine_id=task.engine_id,
            language=task.result.language if task.result else None,
            duration=task.duration,
            char_count=task.char_count,
            queued_at=task.queued_at,
            started_at=task.started_at,
            finished_at=task.finished_at,
            elapsed_seconds=task.elapsed_seconds,
            output_txt=str(task.output_txt) if task.output_txt else None,
            output_srt=str(task.output_srt) if task.output_srt else None,
            text=text,
            aligner_id=task.aligner_id,
            srt_text=str((task.result.raw.get("srt_text") if task.result else "") or ""),
        )


class HistoryStore:
    """线程安全的 JSON 历史库。"""

    def __init__(self, path: Path | None = None, max_entries: int = 500) -> None:
        self.path = path or paths.history_path()
        self.max_entries = max_entries
        self._entries: list[HistoryEntry] = []
        #: worker 线程写入、GUI 线程读取，所有访问都走这把锁
        self._lock = threading.RLock()
        self.load()

    # ---- 读写 ------------------------------------------------------------
    def load(self) -> None:
        with self._lock:
            self._load_unlocked()

    def _load_unlocked(self) -> None:
        if not self.path.exists():
            self._entries = []
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("历史记录读取失败：%s", exc)
            self._entries = []
            return
        raw_entries = payload.get("entries", []) if isinstance(payload, dict) else payload
        entries: list[HistoryEntry] = []
        for item in raw_entries or []:
            try:
                entries.append(HistoryEntry.from_dict(item))
            except (TypeError, ValueError) as exc:
                log.warning("跳过损坏的历史项：%s", exc)
        self._entries = entries[: self.max_entries]

    def save(self) -> None:
        with self._lock:
            payload = {"version": 1, "entries": [entry.to_dict() for entry in self._entries]}
            try:
                _atomic_write_json(self.path, payload)
            except OSError as exc:
                log.error("历史记录写入失败：%s", exc)

    # ---- 查询 ------------------------------------------------------------
    def entries(self) -> list[HistoryEntry]:
        """按完成时间倒序。"""
        with self._lock:
            return sorted(self._entries, key=lambda entry: entry.finished_at or 0.0, reverse=True)

    def get(self, task_id: str) -> HistoryEntry | None:
        with self._lock:
            return next((entry for entry in self._entries if entry.id == task_id), None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    # ---- 变更 ------------------------------------------------------------
    def add_task(self, task: TaskRecord) -> HistoryEntry:
        entry = HistoryEntry.from_task(task, task.text)
        if task.result is not None:
            entry.estimated_timestamps = bool(task.result.raw.get("estimated_timestamps"))
            entry.notes = list(task.result.raw.get("notes") or [])
        self._upsert(entry)
        self.save()
        return entry

    def add_entry(self, entry: HistoryEntry) -> HistoryEntry:
        self._upsert(entry)
        self.save()
        return entry

    def _upsert(self, entry: HistoryEntry) -> None:
        with self._lock:
            self._entries = [existing for existing in self._entries if existing.id != entry.id]
            self._entries.insert(0, entry)
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[: self.max_entries]

    def delete(self, task_id: str) -> bool:
        with self._lock:
            before = len(self._entries)
            self._entries = [entry for entry in self._entries if entry.id != task_id]
            changed = len(self._entries) != before
            if changed:
                self.save()
            return changed

    def clear(self) -> None:
        with self._lock:
            self._entries = []
            self.save()


def new_history_entry_id() -> str:
    return f"h{int(time.time() * 1000)}"
