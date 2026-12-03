"""任务队列 + 工作线程：所有转录都在后台线程执行，GUI 永不阻塞。"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.errors import DependencyMissingError, TaskCancelled
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.models import TaskRecord, TaskStatus, TranscriptResult
from asr_transcriber.engines.manager import EngineManager
from asr_transcriber.pipeline import decode, writers
from asr_transcriber.pipeline.events import STAGE_EXTRACT, ProgressEvent
from asr_transcriber.pipeline.runner import PipelineOptions, TranscriptionPipeline
from asr_transcriber.roles.registry import ALIGNER
from asr_transcriber.services.history import HistoryStore

log = logging.getLogger(__name__)


@dataclass
class QueueCallbacks:
    """队列事件回调（在 worker 线程触发，GUI 需切回主线程）。"""

    on_change: Callable[[TaskRecord], None]
    on_progress: Callable[[TaskRecord, ProgressEvent], None] | None = None
    on_message: Callable[[TaskRecord, str], None] | None = None
    on_completed: Callable[[TaskRecord], None] | None = None
    on_failed: Callable[[TaskRecord], None] | None = None
    on_idle: Callable[[], None] | None = None


class TaskQueue:
    """单 worker 串行队列（GPU 显存只够一个模型，串行反而更快更稳）。"""

    def __init__(
        self,
        *,
        engine_manager: EngineManager,
        config_provider: Callable[[], AppConfig],
        callbacks: QueueCallbacks,
        history: HistoryStore | None = None,
    ) -> None:
        self.engine_manager = engine_manager
        self.config_provider = config_provider
        self.callbacks = callbacks
        self.history = history
        self._pending: deque[TaskRecord] = deque()
        self._current: TaskRecord | None = None
        self._cancel_events: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- 生命周期 --------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="asr-worker", daemon=True)
        self._thread.start()
        log.info("转录工作线程已启动")

    def shutdown(self, timeout: float = 10.0) -> None:
        self._stop.set()
        with self._lock:
            for event in self._cancel_events.values():
                event.set()
            self._wake.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                log.warning("工作线程未在 %.0fs 内退出", timeout)
        self.engine_manager.shutdown()
        log.info("转录工作线程已停止")

    # ---- 提交/取消 -------------------------------------------------------
    def submit(
        self,
        source: Path,
        *,
        engine_id: str,
        language_mode: str,
        media_kind: str = "audio",
    ) -> TaskRecord:
        task = TaskRecord(
            source_path=Path(source),
            engine_id=engine_id,
            language_mode=language_mode,  # type: ignore[arg-type]
            media_kind=media_kind,  # type: ignore[arg-type]
            status=TaskStatus.QUEUED,
        )
        self._enqueue(task)
        return task

    def submit_record(self, task: TaskRecord) -> TaskRecord:
        """重试：沿用原 id，重新排队。"""
        task.reset_for_retry()
        self._enqueue(task)
        return task

    def _enqueue(self, task: TaskRecord) -> None:
        with self._lock:
            self._pending.append(task)
            self._cancel_events[task.id] = threading.Event()
            self._wake.notify()
        self._notify_change(task)

    def cancel(self, task_id: str) -> bool:
        """取消排队中或运行中的任务。"""
        with self._lock:
            for task in list(self._pending):
                if task.id == task_id:
                    self._pending.remove(task)
                    task.status = TaskStatus.CANCELLED
                    task.finished_at = time.time()
                    self._cancel_events.pop(task_id, None)
                    self._notify_change(task)
                    return True
            event = self._cancel_events.get(task_id)
            if event is not None:
                event.set()
                log.info("已请求取消任务：%s", task_id)
                return True
        return False

    def queued_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def current_task(self) -> TaskRecord | None:
        with self._lock:
            return self._current

    def pending_tasks(self) -> list[TaskRecord]:
        with self._lock:
            return list(self._pending)

    # ---- worker ----------------------------------------------------------
    def _worker(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                while not self._pending and not self._stop.is_set():
                    self._wake.wait(timeout=0.5)
                if self._stop.is_set():
                    break
                task = self._pending.popleft()
                self._current = task
                cancel_event = self._cancel_events.setdefault(task.id, threading.Event())

            try:
                self._run_task(task, cancel_event)
            except Exception as exc:  # pragma: no cover - 兜底，不应发生
                log.exception("工作线程未捕获异常：%s", exc)
                self._fail(task, exc, None)
            finally:
                with self._lock:
                    self._current = None
                    self._cancel_events.pop(task.id, None)

            if self._stop.is_set():
                break
            if not self._pending and self.callbacks.on_idle is not None:
                self.callbacks.on_idle()

    def _run_task(self, task: TaskRecord, cancel_event: threading.Event) -> None:
        task.started_at = time.time()
        task.status = TaskStatus.PREPROCESSING
        task.progress = 0.0
        self._notify_change(task)

        config = self.config_provider()
        try:
            if cancel_event.is_set():
                raise TaskCancelled()

            info = decode.probe(task.source_path)
            task.duration = info.duration
            task.media_kind = info.media_kind  # type: ignore[assignment]
            self._notify_change(task)

            caps = self.engine_manager.capabilities(task.engine_id)
            aligner = None
            if config.srt_enabled and not caps.native_timestamps:
                loader = self._load_progress_cb(task)
                aligner = self.engine_manager.get_aligner(config.aligner_id, load_progress=loader)

            engine = self.engine_manager.get(task.engine_id, load_progress=self._load_progress_cb(task))
            self._message(task, tr(tr("加载模型（首次使用需要下载）")))
            engine.load()

            if cancel_event.is_set():
                raise TaskCancelled()

            task.status = TaskStatus.TRANSCRIBING
            task.device_label = self.engine_manager.device.label
            self._notify_change(task)

            options = PipelineOptions(
                language_mode=config.language_mode,  # type: ignore[arg-type]
                want_srt=config.srt_enabled,
                max_cue_chars=config.max_segment_chars,
                output_dir=config.resolved_output_dir(),
            )
            pipeline = TranscriptionPipeline(
                engine,
                aligner,  # type: ignore[arg-type]
                options,
                on_progress=lambda event: self._progress(task, event),
                cancel_event=cancel_event,
            )
            result = pipeline.run(task.source_path)
            self._complete(task, result)
        except TaskCancelled:
            with self._lock:
                task.status = TaskStatus.CANCELLED
                task.finished_at = time.time()
            self._message(task, tr(tr("已取消")))
            self._notify_change(task)
            log.info("任务已取消：%s", task.file_name)
        except DependencyMissingError as exc:
            self._fail(task, exc, exc.extra)
        except Exception as exc:
            log.exception("任务失败：%s", task.file_name)
            self._fail(task, exc, None)

    # ---- 结果处理 --------------------------------------------------------
    def _complete(self, task: TaskRecord, result) -> None:  # type: ignore[no-untyped-def]
        task.status = TaskStatus.COMPLETED
        task.finished_at = time.time()
        task.progress = 1.0
        task.processed_seconds = task.duration
        task.language_mode = self.config_provider().language_mode
        task.output_txt = result.output_txt
        task.output_srt = result.output_srt
        task.aligner_id = result.aligner_id
        task.result = TranscriptResult(
            segments=result.segments,
            language=result.language,
            engine_id=result.engine_id,
            has_timestamps=bool(result.cues),
            raw={
                "estimated_timestamps": result.estimated_timestamps,
                "notes": result.notes,
                "aligner_id": result.aligner_id,
                "media_kind": result.media_kind,
                "engine_capabilities": result.capabilities.to_dict() if result.capabilities else None,
                "srt_text": writers.render_srt(result.cues) if result.cues else "",
            },
        )
        task.duration = result.duration or task.duration
        self._notify_change(task)
        if self.history is not None:
            entry = self.history.add_task(task)
            entry.estimated_timestamps = result.estimated_timestamps
            entry.notes = list(result.notes)
            self.history.save()
        log.info(
            tr(tr("任务完成：%s → %s（用时 %.1fs）")),
            task.file_name,
            task.output_txt,
            task.elapsed_seconds,
        )
        if self.callbacks.on_completed is not None:
            self.callbacks.on_completed(task)

    def _fail(self, task: TaskRecord, exc: BaseException, extra: str | None) -> None:
        task.status = TaskStatus.FAILED
        task.finished_at = time.time()
        message = getattr(exc, "user_message", None) or tr(tr("任务失败"))
        task.error = str(message)
        detail = getattr(exc, "detail", None)
        task.error_detail = str(detail) if detail else None
        task.recovery_extra = extra or (getattr(exc, "extra", None) if isinstance(exc, DependencyMissingError) else None)
        self._notify_change(task)
        log.error("任务失败：%s｜%s｜%s", task.file_name, task.error, task.error_detail or "")
        if self.callbacks.on_failed is not None:
            self.callbacks.on_failed(task)

    # ---- 回调包装 --------------------------------------------------------
    def _notify_change(self, task: TaskRecord) -> None:
        try:
            self.callbacks.on_change(task)
        except Exception:  # pragma: no cover
            log.exception("on_change 回调异常")

    def _progress(self, task: TaskRecord, event: ProgressEvent) -> None:
        task.progress = event.fraction
        task.processed_seconds = event.processed_seconds
        if event.stage in ("infer", "align", "write") and task.status == TaskStatus.PREPROCESSING:
            task.status = TaskStatus.TRANSCRIBING
        if self.callbacks.on_progress is not None:
            try:
                self.callbacks.on_progress(task, event)
            except Exception:  # pragma: no cover
                log.exception("on_progress 回调异常")

    def _message(self, task: TaskRecord, text: str) -> None:
        if self.callbacks.on_message is not None:
            try:
                self.callbacks.on_message(task, text)
            except Exception:  # pragma: no cover
                log.exception("on_message 回调异常")

    def _load_progress_cb(self, task: TaskRecord):  # type: ignore[no-untyped-def]
        def callback(fraction: float, message: str) -> None:
            self._message(task, message)
            task.progress = max(task.progress, 0.01 + 0.04 * max(0.0, min(1.0, fraction)))
            self._progress(
                task,
                ProgressEvent(
                    stage=STAGE_EXTRACT,
                    fraction=task.progress,
                    # 载入对齐器等辅助模型时不能把已处理时长清零，否则界面会闪回 00:00
                    processed_seconds=task.processed_seconds,
                    total_seconds=task.duration,
                    message=message,
                ),
            )

        return callback


def missing_role_extra(role_id: str) -> str:
    """给 GUI 用：某个角色实现缺失依赖时建议安装的 extras。"""
    from asr_transcriber.roles.registry import get_spec

    try:
        return get_spec(ALIGNER, role_id).extra
    except KeyError:
        return "align"
