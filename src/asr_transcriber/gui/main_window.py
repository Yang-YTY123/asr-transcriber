"""主窗口：单窗口 + 可折叠历史侧栏，所有交互围绕"拖入 → 转录 → 预览"。"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import QSize, QTimer
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from asr_transcriber.core import i18n, paths
from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.device import DeviceProfile, detect_device
from asr_transcriber.core.env import configure_hf_environment
from asr_transcriber.core.i18n import target_language_label, tr
from asr_transcriber.core.models import TaskRecord, TaskStatus, language_display
from asr_transcriber.engines import registry
from asr_transcriber.engines.manager import EngineManager
from asr_transcriber.gui.bridge import WorkerBridge
from asr_transcriber.gui.dialogs import AddModelDialog, InstallDialog, LogDialog, SelfCheckDialog
from asr_transcriber.gui.flunet import COLORS, make_button, make_label
from asr_transcriber.gui.widgets import DropZone, HistorySidebar, PreviewPanel, SettingsBar, TaskList
from asr_transcriber.pipeline import decode
from asr_transcriber.roles.registry import ALIGNER, role_available
from asr_transcriber.services import notify, outputs
from asr_transcriber.services.history import HistoryEntry, HistoryStore
from asr_transcriber.services.queue import QueueCallbacks, TaskQueue

log = logging.getLogger(__name__)


class _BridgeLogHandler(logging.Handler):
    def __init__(self, bridge: WorkerBridge) -> None:
        super().__init__()
        self.bridge = bridge
        self.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.bridge.logLine.emit(self.format(record))
        except Exception:  # pragma: no cover
            pass


class MainWindow(QMainWindow):
    """应用主窗口。"""

    def __init__(self, config: AppConfig | None = None) -> None:
        super().__init__()
        self.config = config or AppConfig.load()
        self.config.sanitize()
        configure_hf_environment(
            model_dir=self.config.resolved_model_dir(),
            endpoint=self.config.hf_endpoint,
        )

        self.history = HistoryStore(max_entries=self.config.max_history)
        self.bridge = WorkerBridge()
        self._tasks: dict[str, TaskRecord] = {}
        self._engine_names = {spec.engine_id: spec.localized_name for spec in registry.list_specs()}
        self._preview_task: TaskRecord | None = None
        self._preview_history: HistoryEntry | None = None
        self._device_label = tr("设备：检测中…")
        self._closing = False

        self.engine_manager = EngineManager(
            model_dir=self.config.resolved_model_dir(),
            hf_endpoint=self.config.hf_endpoint,
            device_preference=self.config.device,
        )
        self.queue = TaskQueue(
            engine_manager=self.engine_manager,
            config_provider=lambda: self.config,
            callbacks=QueueCallbacks(
                on_change=self.bridge.taskChanged.emit,
                on_progress=lambda task, event: self.bridge.taskProgress.emit(task, event),
                on_message=lambda task, message: self.bridge.taskMessage.emit(task, message),
                on_completed=self.bridge.taskCompleted.emit,
                on_failed=self.bridge.taskFailed.emit,
                on_idle=self.bridge.queueIdle.emit,
            ),
            history=self.history,
        )

        self._build_ui()
        self._wire_signals()
        self._install_log_handler()
        self.queue.start()
        self._restore_state()
        self._refresh_history()
        self._update_summary()
        self._refresh_srt_availability()

        QTimer.singleShot(300, self._detect_device_async)
        if not self.config.first_run_done:
            QTimer.singleShot(700, self._first_run_wizard)

    # ---- UI --------------------------------------------------------------
    def _build_ui(self) -> None:
        self._engine_names = {spec.engine_id: spec.localized_name for spec in registry.list_specs()}
        self.setWindowTitle(tr("ASR Transcriber · 音视频转文字"))
        self.setMinimumSize(QSize(1000, 680))
        self.resize(self.config.window_width, self.config.window_height)

        central = QWidget()
        central.setObjectName("RootWidget")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(16, 12, 0, 0)
        root.setSpacing(0)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 16, 10)
        left.setSpacing(10)

        header = QHBoxLayout()
        title = make_label("ASR Transcriber", "TitleLabel")
        subtitle = make_label(
            tr("拖进来就能转写 · Qwen3-ASR / faster-whisper · 模型可切换，框架不用改"),
            "SubtitleLabel",
        )
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)

        self._selfcheck_button = make_button(tr("环境自检"))
        self._selfcheck_button.setToolTip(tr("检测 ffmpeg / CUDA / 模型权重，并一键修复"))
        self._log_button = make_button(tr("日志"))
        self._language_button = make_button(target_language_label())
        self._language_button.setToolTip(tr("切换界面语言"))
        self._history_button = make_button(tr("隐藏历史"))
        header.addWidget(self._selfcheck_button)
        header.addWidget(self._log_button)
        header.addWidget(self._language_button)
        header.addWidget(self._history_button)
        left.addLayout(header)

        self.drop_zone = DropZone()
        left.addWidget(self.drop_zone)

        self.task_list = TaskList()
        left.addWidget(self.task_list, 1)

        self.preview = PreviewPanel()
        left.addWidget(self.preview)

        self.settings = SettingsBar(
            engines=self._engine_options(),
            config=self.config,
            srt_available=True,
        )
        left.addWidget(self.settings)
        root.addLayout(left, 1)

        self.history_sidebar = HistorySidebar()
        root.addWidget(self.history_sidebar)

        # 状态栏
        status = self.statusBar()
        self._summary_label = QLabel(tr("已完成 0/0"))
        self._device_status = QLabel(self._device_label)
        self._device_status.setStyleSheet(f"color: {COLORS['muted']};")
        status.addWidget(self._summary_label)
        status.addPermanentWidget(self._device_status)
        status.setSizeGripEnabled(False)

        QShortcut(QKeySequence.StandardKey.Open, self, self._pick_files)
        QShortcut(QKeySequence("Ctrl+L"), self, self._show_log_dialog)
        QShortcut(QKeySequence("F5"), self, self._run_self_check)

    def _engine_options(self) -> list[tuple[str, str, bool, bool]]:
        options: list[tuple[str, str, bool, bool]] = []
        for spec in registry.list_specs():
            try:
                available = registry.engine_available(spec.engine_id)
            except Exception:
                available = False
            options.append((spec.engine_id, spec.localized_name, available, True))
        for engine_id, display_name, reason in registry.invalid_overrides():
            label = tr("{name}（配置无效：{reason}）", name=display_name, reason=tr(reason))
            options.append((engine_id, label, True, False))
        return options

    def _wire_signals(self) -> None:
        # 语言切换会重建整个界面，这里先断开旧连接，避免同一信号触发两次。
        try:
            self.bridge.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.drop_zone.filesDropped.connect(self._enqueue_paths)
        self.drop_zone.browseRequested.connect(self._pick_files)
        self.task_list.taskClicked.connect(self._open_task_preview)

        self.preview.copyRequested.connect(self._copy_preview)
        self.preview.openFileRequested.connect(self._open_preview_file)
        self.preview.openFolderRequested.connect(self._open_preview_folder)
        self.preview.retryRequested.connect(self._retry_preview)
        self.preview.installDepsRequested.connect(self._install_extra_dialog)
        self.preview.closeRequested.connect(self._close_preview)

        self.settings.settingsChanged.connect(self._on_settings_changed)
        self.settings.addModelRequested.connect(self._add_custom_model)
        self._selfcheck_button.clicked.connect(self._run_self_check)
        self._log_button.clicked.connect(self._show_log_dialog)
        self._language_button.clicked.connect(self._switch_language)
        self._history_button.clicked.connect(self._toggle_history)

        self.history_sidebar.previewRequested.connect(self._preview_history_entry)
        self.history_sidebar.locateRequested.connect(self._locate_history_entry)
        self.history_sidebar.retryRequested.connect(self._retry_history_entry)
        self.history_sidebar.deleteRequested.connect(self._delete_history_entry)
        self.history_sidebar.deleteFilesRequested.connect(self._delete_history_files)
        self.history_sidebar.renameRequested.connect(self._rename_history_entry)
        self.history_sidebar.clearRequested.connect(self._clear_history)

        self.bridge.taskChanged.connect(self._on_task_changed)
        self.bridge.taskProgress.connect(self._on_task_progress)
        self.bridge.taskMessage.connect(self._on_task_message)
        self.bridge.taskCompleted.connect(self._on_task_completed)
        self.bridge.taskFailed.connect(self._on_task_failed)
        self.bridge.queueIdle.connect(self._update_summary)
        self.bridge.deviceReady.connect(self._on_device_ready)

        if not hasattr(self, "_timer"):
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(1000)

    def _install_log_handler(self) -> None:
        self._log_handler = _BridgeLogHandler(self.bridge)
        logging.getLogger().addHandler(self._log_handler)

    def _restore_state(self) -> None:
        self.history_sidebar.setVisible(self.config.history_visible)
        self._history_button.setText(tr("隐藏历史") if self.config.history_visible else tr("显示历史"))

    def _switch_language(self) -> None:
        """在中文/英文之间切换，并原地重建界面（不重启进程、不丢任务队列）。"""
        new_language = "en" if i18n.language() == "zh" else "zh"
        i18n.set_language(new_language)
        self.config.ui_language = new_language
        self.config.save()
        self._rebuild_ui()

    def _rebuild_ui(self) -> None:
        """按当前语言重建控件；队列、历史与运行中的任务保持不变。"""
        preview_task = self._preview_task.id if self._preview_task else None
        preview_history = self._preview_history.id if self._preview_history else None
        self._preview_task = None
        self._preview_history = None

        old = self.centralWidget()
        self.setCentralWidget(QWidget())
        if old is not None:
            old.deleteLater()
        status = self.statusBar()
        for child in status.findChildren(QWidget):
            child.setParent(None)
            child.deleteLater()

        self._build_ui()
        self._wire_signals()
        # bridge.disconnect() 会一并断开日志处理器，这里恢复，保证日志面板继续收到新日志。
        self.bridge.logLine.connect(self._log_handler.emit)
        for task in self._tasks.values():
            self.task_list.add_task(task, self._engine_names.get(task.engine_id, task.engine_id))
        self._restore_state()
        self._refresh_history()
        self._update_summary()
        self._refresh_srt_availability()
        self._device_status.setText(self._device_label)
        if preview_task and preview_task in self._tasks:
            self._open_task_preview(preview_task)
        elif preview_history:
            self._preview_history_entry(preview_history)

    # ---- 任务 ------------------------------------------------------------
    def _pick_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(decode.SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self, tr("选择音频或视频文件"), "", tr("音视频文件 ({patterns})", patterns=patterns)
        )
        if files:
            self._enqueue_paths(files)

    def _enqueue_paths(self, raw_paths: list[str]) -> None:
        files: list[Path] = []
        for raw in raw_paths:
            path = Path(raw)
            if path.is_dir():
                files.extend(
                    child for child in path.iterdir() if child.is_file() and decode.is_supported_file(child)
                )
            elif path.is_file() and decode.is_supported_file(path):
                files.append(path)

        if not files:
            self._toast(tr("没有找到支持的文件（支持 mp4/mkv/mp3/wav/m4a/flac 等）"))
            return

        engine_id = self.config.engine_id
        if not self._ensure_engine_dependencies(engine_id):
            return

        for path in files:
            media_kind = "video" if path.suffix.lower() in decode.VIDEO_EXTENSIONS else "audio"
            try:
                self.queue.submit(
                    path,
                    engine_id=engine_id,
                    language_mode=self.config.language_mode,
                    media_kind=media_kind,
                )
            except Exception as exc:  # pragma: no cover
                log.exception("提交任务失败")
                self._toast(tr("提交失败：{error}", error=exc))
        self._toast(tr("已加入队列：{count} 个文件", count=len(files)))
        self._update_summary()

    def _ensure_engine_dependencies(self, engine_id: str) -> bool:
        try:
            missing = registry.missing_dependencies(engine_id)
        except Exception:
            return True
        if not missing:
            return True
        spec = registry.get_spec(engine_id)
        box = QMessageBox(self)
        box.setWindowTitle(tr("缺少引擎依赖"))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(tr("引擎「{engine}」缺少组件：\n{modules}", engine=spec.localized_name, modules=", ".join(missing)))
        box.setInformativeText(
            tr(
                "是否现在自动安装 extras[{extra}]？\n安装过程无需命令行，使用国内镜像下载。",
                extra=spec.extra,
            )
        )
        install_button = box.addButton(tr("现在安装"), QMessageBox.ButtonRole.AcceptRole)
        skip_button = box.addButton(tr("暂不安装"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is install_button:
            dialog = InstallDialog(spec.extra, self)
            dialog.start()
            dialog.exec()
            self._refresh_engine_state()
            if not dialog.ok:
                self._toast(tr("依赖安装未完成，可稍后在任务失败处重试"))
                return False
            return True
        return box.clickedButton() is skip_button

    def _on_task_changed(self, task: TaskRecord) -> None:
        self._tasks[task.id] = task
        engine_name = self._engine_names.get(task.engine_id, task.engine_id)
        if self.task_list.has_task(task.id):
            self.task_list.update_task(task, engine_name)
        else:
            self.task_list.add_task(task, engine_name)
        if self._preview_task is not None and self._preview_task.id == task.id:
            self._refresh_preview_for_task(task)
        self._update_summary()

    def _on_task_progress(self, task: TaskRecord, event) -> None:  # type: ignore[no-untyped-def]
        self._tasks[task.id] = task
        self.task_list.update_task(task, self._engine_names.get(task.engine_id, task.engine_id))
        self._update_summary()

    def _on_task_message(self, task: TaskRecord, message: str) -> None:
        self.task_list.set_row_message(task.id, message)
        if task.status in (TaskStatus.PREPROCESSING, TaskStatus.TRANSCRIBING):
            self.statusBar().showMessage(tr("{name}：{message}", name=task.file_name, message=message), 4000)

    def _on_task_completed(self, task: TaskRecord) -> None:
        self.task_list.update_task(task, self._engine_names.get(task.engine_id, task.engine_id))
        self._refresh_history()
        if self._preview_task is not None and self._preview_task.id == task.id:
            self.preview.show_completed(task)
        message = tr("{name} 转录完成，共 {count} 字", name=task.file_name, count=task.char_count)
        notify.notify(
            tr("转录完成"),
            tr(
                "{name} · {count} 字 · {elapsed}",
                name=task.file_name,
                count=task.char_count,
                elapsed=paths.human_duration(task.elapsed_seconds),
            ),
            enabled=self.config.notification_enabled,
        )
        notify.beep()
        self.statusBar().showMessage(message, 8000)
        self._update_summary()

    def _on_task_failed(self, task: TaskRecord) -> None:
        self.task_list.update_task(task, self._engine_names.get(task.engine_id, task.engine_id))
        if self._preview_task is not None and self._preview_task.id == task.id:
            self.preview.show_failed(task)
        notify.notify(
            tr("转录失败"),
            tr("{name}：{error}", name=task.file_name, error=task.error or tr("未知错误")),
            enabled=self.config.notification_enabled,
        )
        self.statusBar().showMessage(
            tr("任务失败：{name}（点击该行可查看原因并重试）", name=task.file_name), 10000
        )
        self._update_summary()

    # ---- 预览 ------------------------------------------------------------
    def _open_task_preview(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        self.task_list.select(task_id)
        self._preview_history = None
        self._preview_task = task
        if task.status == TaskStatus.COMPLETED:
            self.preview.show_completed(task)
        elif task.status == TaskStatus.FAILED:
            self.preview.show_failed(task)
        else:
            self.statusBar().showMessage(tr("任务完成后即可查看全文"), 3000)

    def _refresh_preview_for_task(self, task: TaskRecord) -> None:
        if task.status == TaskStatus.COMPLETED:
            self.preview.show_completed(task)
        elif task.status == TaskStatus.FAILED:
            self.preview.show_failed(task)

    def _close_preview(self) -> None:
        self.preview.hide()
        self._preview_task = None
        self._preview_history = None
        self.task_list.select(None)

    def _copy_preview(self) -> None:
        QApplication.clipboard().setText(self.preview.text())
        self.statusBar().showMessage(tr("已复制全文到剪贴板"), 3000)

    def _open_preview_file(self) -> None:
        if self._preview_task is not None:
            self._open_task_file(self._preview_task)
        elif self._preview_history is not None:
            self._open_history_file(self._preview_history)

    def _open_preview_folder(self) -> None:
        target: Path | None = None
        if self._preview_task is not None:
            target = self._preview_task.output_txt or self._preview_task.output_srt
            if target is None:
                target = self._preview_task.source_path
        elif self._preview_history is not None:
            raw = self._preview_history.output_txt or self._preview_history.output_srt
            target = Path(raw) if raw else Path(self._preview_history.source_path)
        if target is None:
            return
        try:
            outputs.reveal_in_explorer(Path(target))
        except Exception as exc:
            QMessageBox.warning(self, tr("打开失败"), str(exc))

    def _open_task_file(self, task: TaskRecord) -> None:
        path = task.output_txt
        try:
            if path is None or not Path(path).exists():
                if not task.text:
                    raise FileNotFoundError(tr("输出文件不存在，且没有可重新导出的文本快照"))
                path = outputs.unique_output_path(
                    self.config.resolved_output_dir(), task.source_path.stem, ".txt"
                )
                outputs.write_txt(Path(path), task.text)
                task.output_txt = Path(path)
                self._refresh_history()
            outputs.open_file(Path(path))
        except Exception as exc:
            QMessageBox.warning(self, tr("打开失败"), str(exc))

    def _open_history_file(self, entry: HistoryEntry) -> None:
        try:
            path = Path(entry.output_txt) if entry.output_txt else None
            if path is None or not path.exists():
                target_dir = self.config.resolved_output_dir()
                stem = Path(entry.output_name).stem or Path(entry.file_name).stem
                path = outputs.unique_output_path(target_dir, stem, ".txt")
                outputs.write_txt(path, entry.text)
                entry.output_txt = str(path)
                self.history.save()
                self._refresh_history()
                self.statusBar().showMessage(tr("已从历史快照重新导出：{name}", name=path.name), 6000)
            outputs.open_file(path)
        except Exception as exc:
            QMessageBox.warning(self, tr("打开失败"), str(exc))

    def _retry_preview(self) -> None:
        if self._preview_task is None:
            return
        task = self._preview_task
        if not task.source_path.is_file():
            QMessageBox.warning(
                self, tr("无法重试"), tr("源文件不存在：{source}", source=task.source_path)
            )
            return
        self.queue.submit_record(task)
        self.statusBar().showMessage(tr("已重新排队：{name}", name=task.file_name), 4000)
        self.preview.hide()

    def _install_extra_dialog(self, extra: str) -> None:
        dialog = InstallDialog(extra, self)
        dialog.start()
        dialog.exec()
        self._refresh_engine_state()
        if dialog.ok:
            self.statusBar().showMessage(
                tr("extras[{extra}] 安装完成，可点击重试", extra=extra), 6000
            )

    # ---- 历史 ------------------------------------------------------------
    def _refresh_history(self) -> None:
        self.history.load()
        self.history_sidebar.refresh(self.history.entries())

    def _preview_history_entry(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        self._preview_task = None
        self._preview_history = entry
        language = language_display(entry.language)
        meta = " · ".join(
            [
                language,
                tr("{count} 字", count=entry.char_count),
                tr("音频 {duration}", duration=paths.human_duration(entry.duration)),
                tr("耗时 {duration}", duration=paths.human_duration(entry.elapsed_seconds)),
                time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.finished_at or entry.queued_at)),
            ]
        )
        self.preview.show_history(entry.output_name, meta, entry.text)
        exists = bool(entry.output_txt) and Path(entry.output_txt).exists()
        self.preview.set_open_enabled(exists or bool(entry.text))

    def _locate_history_entry(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        raw = entry.output_txt or entry.output_srt
        target = Path(raw) if raw else Path(entry.source_path)
        try:
            outputs.reveal_in_explorer(target)
        except Exception as exc:
            QMessageBox.warning(self, tr("定位失败"), str(exc))

    def _retry_history_entry(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        source = Path(entry.source_path)
        if not source.is_file():
            QMessageBox.warning(
                self, tr("无法重新识别"), tr("源文件已不存在：\n{source}", source=source)
            )
            return
        self.queue.submit(
            source,
            engine_id=self.config.engine_id,
            language_mode=self.config.language_mode,
            media_kind=entry.media_kind,
        )
        self.statusBar().showMessage(tr("已重新排队：{name}", name=entry.file_name), 4000)

    def _delete_history_entry(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        confirm = QMessageBox.question(
            self,
            tr("删除记录"),
            tr(
                "确定删除历史记录「{name}」吗？\n（不会删除已输出的 txt/srt 文件）",
                name=entry.file_name,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.history.delete(entry_id)
            self._refresh_history()
            if self._preview_history is not None and self._preview_history.id == entry_id:
                self._close_preview()
            self.statusBar().showMessage(tr("已删除历史记录：{name}", name=entry.file_name), 5000)

    # ---- 历史：删除文件 / 重命名 / 清空 -----------------------------------
    def _delete_entry_files(self, entry: HistoryEntry) -> tuple[int, int, int]:
        """删除一条记录的 txt/srt，返回 (删除数, 缺失数, 失败数)。"""
        deleted = missing = failed = 0
        for raw in (entry.output_txt, entry.output_srt):
            if not raw:
                continue
            path = Path(raw)
            if not path.exists():
                missing += 1
                continue
            try:
                path.unlink()
                deleted += 1
            except OSError as exc:
                failed += 1
                log.warning("删除输出文件失败：%s（%s）", path, exc)
        return deleted, missing, failed

    def _delete_history_files(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        targets = "、".join(
            Path(raw).name for raw in (entry.output_txt, entry.output_srt) if raw
        ) or tr("（无输出文件路径）")
        confirm = QMessageBox.question(
            self,
            tr("删除文件及记录"),
            tr(
                "确定删除「{name}」及其输出文件吗？\n\n将删除：{targets}\n"
                "删除后无法恢复；已有其他文件不受影响。",
                name=entry.file_name,
                targets=targets,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        deleted, missing, failed = self._delete_entry_files(entry)
        self.history.delete(entry_id)
        self._refresh_history()
        if self._preview_history is not None and self._preview_history.id == entry_id:
            self._close_preview()
        message = tr(
            "已删除历史记录「{name}」，并删除 {deleted} 个输出文件。",
            name=entry.file_name,
            deleted=deleted,
        )
        if missing:
            message += tr("\n另有 {missing} 个文件未找到（可能已被移动或删除），记录已一并删除。", missing=missing)
        if failed:
            message += tr("\n有 {failed} 个文件删除失败，请手动处理。", failed=failed)
        QMessageBox.information(self, tr("已删除"), message)

    def _ask_clear_history_mode(self, count: int) -> str:
        """询问清空方式，返回 ``files`` / ``records`` / ``cancel``。"""
        box = QMessageBox(self)
        box.setWindowTitle(tr("清空历史记录"))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(tr("共 {count} 条历史记录，清空后无法恢复。", count=count))
        box.setInformativeText(tr("请选择清空方式（输出目录中的 txt/srt 是否一起删除）："))
        delete_button = box.addButton(
            tr("删除文件及历史记录"), QMessageBox.ButtonRole.DestructiveRole
        )
        keep_button = box.addButton(tr("仅删除历史记录"), QMessageBox.ButtonRole.AcceptRole)
        cancel_button = box.addButton(tr("取消"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is delete_button:
            return "files"
        if clicked is keep_button:
            return "records"
        return "cancel"

    def _clear_history(self) -> None:
        entries = self.history.entries()
        if not entries:
            QMessageBox.information(self, tr("清空历史记录"), tr("历史记录已经是空的。"))
            return
        mode = self._ask_clear_history_mode(len(entries))
        if mode == "cancel":
            return

        with_files = mode == "files"
        deleted = missing = failed = 0
        if with_files:
            for entry in entries:
                d, m, f = self._delete_entry_files(entry)
                deleted += d
                missing += m
                failed += f
        count = len(entries)
        self.history.clear()
        self._refresh_history()
        self._close_preview()

        message = tr("已清空 {count} 条历史记录。", count=count)
        if with_files:
            message += tr("同时删除 {deleted} 个输出文件。", deleted=deleted)
            if missing:
                message += tr("\n{missing} 个文件未找到（可能已被移动或删除）。", missing=missing)
            if failed:
                message += tr("\n{failed} 个文件删除失败，请手动处理。", failed=failed)
        else:
            message += tr("输出文件已全部保留。")
        QMessageBox.information(self, tr("清空完成"), message)

    def _ask_rename_conflict(self, name: str) -> str:
        """同名文件时询问处理方式，返回 ``auto`` 或 ``cancel``。"""
        box = QMessageBox(self)
        box.setWindowTitle(tr("存在同名文件"))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(tr("输出目录中已存在「{name}」。", name=name))
        box.setInformativeText(
            tr(
                "不会覆盖已有文件：旧文件保持不动，也不会影响其他历史记录。\n"
                "可以自动命名（新文件以「名称（1）」落盘并同步历史），或取消本次改名。"
            )
        )
        auto_button = box.addButton(tr("自动命名"), QMessageBox.ButtonRole.AcceptRole)
        cancel_button = box.addButton(tr("取消"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        return "auto" if box.clickedButton() is auto_button else "cancel"

    def _rename_history_entry(self, entry_id: str) -> None:
        entry = self.history.get(entry_id)
        if entry is None:
            return
        if not entry.output_txt:
            QMessageBox.warning(
                self, tr("无法重命名"), tr("这条记录没有关联的输出文件，无法重命名。")
            )
            return
        old_txt = Path(entry.output_txt)
        if not old_txt.exists():
            QMessageBox.warning(
                self,
                tr("无法重命名"),
                tr(
                    "输出文件不存在：\n{path}\n\n请先用「定位输出文件」确认文件位置。",
                    path=old_txt,
                ),
            )
            return

        new_name, ok = QInputDialog.getText(
            self,
            tr("重命名"),
            tr("新的文件名（含扩展名，与资源管理器一致）："),
            text=entry.output_name,
        )
        if not ok:
            return
        name = str(new_name).strip()
        if not name:
            QMessageBox.warning(self, tr("文件名无效"), tr("文件名不能为空。"))
            return
        invalid = any(ch in '<>:"/\\|?*' for ch in name) or name in {".", ".."}
        if invalid or any(ord(ch) < 32 for ch in name):
            QMessageBox.warning(
                self, tr("文件名无效"), tr("文件名包含 \\ / : * ? \" < > | 等非法字符，请修改后重试。")
            )
            return
        name = name.rstrip(" .")
        if not name:
            QMessageBox.warning(self, tr("文件名无效"), tr("文件名不能为空。"))
            return

        target = old_txt.parent / name
        same_file = os.path.normcase(str(target)) == os.path.normcase(str(old_txt))
        if not same_file and target.exists():
            if self._ask_rename_conflict(target.name) != "auto":
                return
            target = outputs.auto_rename_path(target)
            name = target.name

        old_srt = Path(entry.output_srt) if entry.output_srt else None
        try:
            new_txt, new_srt = outputs.rename_output(old_txt, old_srt, name)
        except Exception as exc:
            QMessageBox.warning(self, tr("重命名失败"), str(exc))
            return

        entry.file_name = new_txt.name
        entry.output_txt = str(new_txt)
        entry.output_srt = str(new_srt) if new_srt else None
        self.history.add_entry(entry)
        self._refresh_history()
        if self._preview_history is not None and self._preview_history.id == entry_id:
            self._preview_history_entry(entry_id)
        self.statusBar().showMessage(tr("已重命名为：{name}", name=new_txt.name), 6000)

    # ---- 设置 ------------------------------------------------------------
    def _on_settings_changed(self) -> None:
        self.config.save()
        self._refresh_srt_availability()
        self._update_summary()

    def _srt_available(self) -> bool:
        try:
            caps = registry.capabilities_for(self.config.engine_id)
        except Exception:
            return True
        if caps.native_timestamps:
            return True
        return role_available(ALIGNER, "qwen3-forced-aligner")

    def _refresh_srt_availability(self) -> None:
        self.settings.set_srt_available(self._srt_available())

    def _refresh_engine_state(self) -> None:
        self._engine_names = {spec.engine_id: spec.localized_name for spec in registry.list_specs()}
        self.settings.refresh_engine_availability(self._engine_options())
        self._refresh_srt_availability()

    def _add_custom_model(self) -> None:
        dialog = AddModelDialog(self)
        dialog.modelAdded.connect(self._on_custom_model_added)
        dialog.exec()

    def _on_custom_model_added(self, engine_id: str) -> None:
        self.config.engine_id = engine_id
        self.config.save()
        self._refresh_engine_state()
        self.settings.select_engine(engine_id)
        spec = registry.get_spec(engine_id)
        self._toast(tr("已添加自定义模型：{name}", name=spec.localized_name))
        self._ensure_engine_dependencies(engine_id)

    # ---- 窗口动作 --------------------------------------------------------
    def _run_self_check(self) -> None:
        dialog = SelfCheckDialog(self.config, deep=True, parent=self)
        dialog.start_checks()
        dialog.exec()
        self.config.first_run_done = True
        self.config.save()
        self._refresh_engine_state()

    def _show_log_dialog(self) -> None:
        LogDialog(self).exec()

    def _toggle_history(self) -> None:
        visible = not self.history_sidebar.isVisible()
        self.history_sidebar.setVisible(visible)
        self.config.history_visible = visible
        self.config.save()
        self._history_button.setText(tr("隐藏历史") if visible else tr("显示历史"))

    def _first_run_wizard(self) -> None:
        if self.config.first_run_done or self._closing:
            return
        dialog = SelfCheckDialog(self.config, deep=True, parent=self)
        dialog.setWindowTitle(tr("首次启动自检"))
        dialog.start_checks()
        dialog.exec()
        self.config.first_run_done = True
        self.config.save()
        self._refresh_engine_state()
        self._toast(tr("自检完成。把音视频文件拖进窗口即可开始转录。"))

    def _detect_device_async(self) -> None:
        preference = self.config.device

        def work() -> None:
            try:
                profile: DeviceProfile | None = detect_device(preference)
            except Exception:  # pragma: no cover
                profile = None
            self.bridge.deviceReady.emit(profile)

        threading.Thread(target=work, name="device-detect", daemon=True).start()

    def _on_device_ready(self, profile: DeviceProfile | None) -> None:
        if profile is None:
            self._device_status.setText(tr("设备：未知"))
            return
        self._device_label = tr("设备：{device}", device=profile.label)
        self._device_status.setText(self._device_label)
        if not profile.is_gpu:
            self.statusBar().showMessage(profile.slow_warning, 12000)

    # ---- 状态 ------------------------------------------------------------
    def _tick(self) -> None:
        now = time.time()
        del now
        for task in self._tasks.values():
            if task.status in (TaskStatus.QUEUED, TaskStatus.PREPROCESSING, TaskStatus.TRANSCRIBING):
                self.task_list.update_task(task, self._engine_names.get(task.engine_id, task.engine_id))
        self._update_summary()

    def _update_summary(self) -> None:
        tasks = list(self._tasks.values())
        total = len(tasks)
        completed = sum(1 for task in tasks if task.status == TaskStatus.COMPLETED)
        failed = sum(1 for task in tasks if task.status == TaskStatus.FAILED)
        elapsed = sum(task.elapsed_seconds for task in tasks if task.status == TaskStatus.COMPLETED)
        running = sum(
            1
            for task in tasks
            if task.status in (TaskStatus.PREPROCESSING, TaskStatus.TRANSCRIBING)
        )
        queued = self.queue.queued_count()
        parts = [
            tr("已完成 {done}/{total}", done=completed, total=total),
            tr("累计耗时 {elapsed}", elapsed=paths.human_seconds(elapsed)),
        ]
        if running:
            parts.append(tr("转录中 {count}", count=running))
        if queued:
            parts.append(tr("队列 {count}", count=queued))
        if failed:
            parts.append(tr("失败 {count}", count=failed))
        if self._summary_label is not None:
            self._summary_label.setText(" · ".join(parts))

    def _toast(self, text: str, msec: int = 5000) -> None:
        self.statusBar().showMessage(text, msec)

    # ---- 关闭 ------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:
        active = any(
            task.status in (TaskStatus.PREPROCESSING, TaskStatus.TRANSCRIBING) for task in self._tasks.values()
        )
        if active or self.queue.queued_count() > 0:
            confirm = QMessageBox.question(
                self,
                tr("退出确认"),
                tr("还有任务在处理中，退出将取消这些任务。确定要退出吗？"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._closing = True
        self.config.window_width = max(1000, self.width())
        self.config.window_height = max(680, self.height())
        self.config.save()
        self.history.save()
        try:
            logging.getLogger().removeHandler(self._log_handler)
        except Exception:
            pass
        self.queue.shutdown(timeout=5.0)
        event.accept()
