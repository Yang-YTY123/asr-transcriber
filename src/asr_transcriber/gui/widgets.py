"""主窗口用到的复合控件：拖拽区、任务行/列表、预览面板、设置栏、历史侧栏。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from asr_transcriber.core import paths
from asr_transcriber.core.models import TaskRecord, TaskStatus, language_display
from asr_transcriber.gui.flunet import (
    COLORS,
    ToggleSwitch,
    make_button,
    make_combo,
    make_label,
    make_progress_bar,
)
from asr_transcriber.pipeline import decode

_STATUS_COLOR = {
    TaskStatus.QUEUED: COLORS["queued"],
    TaskStatus.PREPROCESSING: COLORS["accent"],
    TaskStatus.TRANSCRIBING: COLORS["accent"],
    TaskStatus.COMPLETED: COLORS["success"],
    TaskStatus.FAILED: COLORS["error"],
    TaskStatus.CANCELLED: COLORS["faint"],
}

_MEDIA_ICON = {"video": "🎬", "audio": "🎵"}


def _engine_display(engine_id: str) -> str:
    """引擎 id → 展示名（找不到时原样返回，GUI 不因注册表问题崩溃）。"""
    try:
        from asr_transcriber.engines import registry

        return registry.get_spec(engine_id).display_name
    except Exception:  # pragma: no cover - 仅用于展示
        return engine_id


class ElidedLabel(QLabel):
    """按可用宽度省略显示的 QLabel（悬停显示全文）。"""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setToolTip(text)
        self.setMinimumWidth(40)

    def setText(self, text: str) -> None:
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self.update()

    def full_text(self) -> str:
        return self._full_text

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        painter = QPainter(self)
        metrics = self.fontMetrics()
        elided = metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, self.width())
        painter.setPen(QColor(self.palette().color(self.foregroundRole())))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)


class DropZone(QWidget):
    """拖拽区：支持多文件、视频音频统一入口。"""

    filesDropped = Signal(list)
    browseRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        self.setMaximumHeight(190)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(6)

        self._icon = make_label("🎬 🎵", "DropIcon")
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title = make_label("把音频或视频拖到这里", "DropTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint = make_label(
            "支持 mp4 / mkv / mov / avi / mp3 / wav / m4a / flac / aac / ogg · 可一次拖入多个文件",
            "DropHint",
            wrap=True,
        )
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub = make_label(
            "点击此处也可以选择文件 · 视频自动抽取音轨，无需任何设置",
            "FaintLabel",
        )
        self._sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self._icon)
        layout.addWidget(self._title)
        layout.addWidget(self._hint)
        layout.addWidget(self._sub)

    # ---- 拖拽 ------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._has_supported(event.mimeData()):
            event.acceptProposedAction()
            self._set_drag_active(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._has_supported(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._set_drag_active(False)
        files = self._collect_paths(event.mimeData())
        if files:
            event.acceptProposedAction()
            self.filesDropped.emit(files)
        else:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self.browseRequested.emit()
        super().mouseReleaseEvent(event)

    def _set_drag_active(self, active: bool) -> None:
        self.setProperty("dragActive", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    @staticmethod
    def _has_supported(mime) -> bool:  # type: ignore[no-untyped-def]
        return bool(DropZone._collect_paths(mime))

    @staticmethod
    def _collect_paths(mime) -> list[str]:  # type: ignore[no-untyped-def]
        paths: list[str] = []
        if not mime.hasUrls():
            return paths
        for url in mime.urls():
            local = url.toLocalFile()
            if local and decode.is_supported_file(Path(local)) and Path(local).is_file():
                paths.append(local)
        return paths


class TaskRow(QFrame):
    """任务列表中的一行：图标、文件名、时长/引擎/语言、状态、真实进度、时间记录。"""

    clicked = Signal(str)

    def __init__(self, task: TaskRecord, engine_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TaskRow")
        self.setProperty("status", task.status.value)
        self.setProperty("selected", "false")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.task_id = task.id
        self._engine_name = engine_name
        self._message = ""
        self._status_color = QColor(_STATUS_COLOR[task.status])

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(10)

        self._icon = make_label(_MEDIA_ICON.get(task.media_kind, "🎵"))
        self._icon.setFixedWidth(26)
        font = self._icon.font()
        font.setPointSize(16)
        self._icon.setFont(font)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self._icon)

        center = QVBoxLayout()
        center.setSpacing(5)
        self._name = ElidedLabel(task.file_name)
        name_font = QFont(self._name.font())
        name_font.setPointSize(name_font.pointSize() + 1)
        name_font.setWeight(QFont.Weight.DemiBold)
        self._name.setFont(name_font)
        self._meta = make_label("", "MetaLabel")
        self._times = make_label("", "FaintLabel")
        self._error = make_label("", "FaintLabel", wrap=False)
        self._error.setStyleSheet(f"color: {COLORS['error']}; font-size: 11px;")
        self._error.hide()
        center.addWidget(self._name)
        center.addWidget(self._meta)
        center.addWidget(self._times)
        center.addWidget(self._error)
        outer.addLayout(center, 1)

        right = QVBoxLayout()
        right.setSpacing(4)
        right.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._status = make_label("", "StatusLabel")
        self._status.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._progress = make_progress_bar()
        self._progress.setFixedWidth(150)
        self._progress_text = make_label("", "FaintLabel")
        self._progress_text.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self._status)
        right.addWidget(self._progress)
        right.addWidget(self._progress_text)
        outer.addLayout(right)

        self.update_task(task, engine_name)

    # ---- 刷新 ------------------------------------------------------------
    def update_task(self, task: TaskRecord, engine_name: str | None = None) -> None:
        self.task_id = task.id
        if engine_name:
            self._engine_name = engine_name
        self._icon.setText(_MEDIA_ICON.get(task.media_kind, "🎵"))
        self._name.setText(task.file_name)

        meta_parts = [paths.human_duration(task.duration) if task.duration else "时长待探测"]
        meta_parts.append(self._engine_name)
        language = task.result.language if task.result else None
        if language:
            meta_parts.append(language_display(language))
        meta_parts.append(f"{task.char_count} 字" if task.char_count else "0 字")
        self._meta.setText(" · ".join(part for part in meta_parts if part))

        self._times.setText(self._describe_times(task))

        self._status.setText(task.status.label)
        self._status.setStyleSheet(
            f"color: {_STATUS_COLOR[task.status]}; font-size: 12px; font-weight: 600;"
        )
        self.setProperty("status", task.status.value)
        self.style().unpolish(self)
        self.style().polish(self)

        self._error.setVisible(task.status == TaskStatus.FAILED and bool(task.error))
        if task.status == TaskStatus.FAILED:
            self._error.setText(task.error or "任务失败")
            self.setToolTip(f"{task.error or ''}\n{task.error_detail or ''}".strip())

        in_progress = task.status in (TaskStatus.PREPROCESSING, TaskStatus.TRANSCRIBING)
        self._progress.setVisible(in_progress)
        if in_progress:
            percent = int(max(0.0, min(1.0, task.progress)) * 100)
            self._progress.setValue(percent)
            processed = paths.human_duration(task.processed_seconds)
            total = paths.human_duration(task.duration)
            if task.status == TaskStatus.PREPROCESSING and self._message:
                self._progress_text.setText(self._message)
            else:
                self._progress_text.setText(f"已处理 {processed} / 总 {total}")
        elif task.status == TaskStatus.COMPLETED:
            self._progress.setVisible(False)
            self._progress_text.setText(f"用时 {paths.human_duration(task.elapsed_seconds)}")
        else:
            self._progress_text.setText("")

    def set_message(self, message: str) -> None:
        self._message = message
        if self._progress.isVisible():
            self._progress_text.setText(message)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    @staticmethod
    def _describe_times(task: TaskRecord) -> str:
        def clock(value: float | None) -> str:
            if not value:
                return "—"
            return time.strftime("%H:%M:%S", time.localtime(value))

        parts = [
            f"加入 {clock(task.queued_at)}",
            f"开始 {clock(task.started_at)}",
            f"结束 {clock(task.finished_at)}",
            f"耗时 {paths.human_duration(task.elapsed_seconds)}",
        ]
        if task.started_at is not None or task.status == TaskStatus.QUEUED:
            parts.append(f"排队 {paths.human_duration(task.queued_seconds)}")
        return " · ".join(parts)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.task_id)
        super().mouseReleaseEvent(event)


class TaskList(QWidget):
    """可滚动的任务列表（每行是自定义 TaskRow）。"""

    taskClicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self._title = make_label("任务列表", "SubtitleLabel")
        self._hint = make_label("拖入文件后自动开始", "FaintLabel")
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._hint)
        layout.addLayout(header)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._container = QWidget()
        self._container.setObjectName("RootWidget")
        self._rows_layout = QVBoxLayout(self._container)
        self._rows_layout.setContentsMargins(0, 0, 6, 0)
        self._rows_layout.setSpacing(6)
        self._rows_layout.addStretch(1)
        self._scroll.setWidget(self._container)
        layout.addWidget(self._scroll, 1)

        self._empty = make_label("还没有任务 · 拖入音视频文件开始转录", "FaintLabel")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rows_layout.insertWidget(0, self._empty)

        self._rows: dict[str, TaskRow] = {}
        self._selected: str | None = None

    # ---- 增删改 ----------------------------------------------------------
    def add_task(self, task: TaskRecord, engine_name: str) -> TaskRow:
        self._empty.hide()
        row = TaskRow(task, engine_name)
        row.clicked.connect(self.taskClicked.emit)
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        self._rows[task.id] = row
        return row

    def has_task(self, task_id: str) -> bool:
        return task_id in self._rows

    def update_task(self, task: TaskRecord, engine_name: str | None = None) -> None:
        row = self._rows.get(task.id)
        if row is None:
            return
        row.update_task(task, engine_name)
        if task.id == self._selected:
            row.set_selected(True)

    def set_row_message(self, task_id: str, message: str) -> None:
        row = self._rows.get(task_id)
        if row is not None:
            row.set_message(message)

    def select(self, task_id: str | None) -> None:
        if self._selected and self._selected in self._rows:
            self._rows[self._selected].set_selected(False)
        self._selected = task_id
        if task_id and task_id in self._rows:
            self._rows[task_id].set_selected(True)

    def clear(self) -> None:
        for row in self._rows.values():
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
        self._empty.show()

    def task_ids(self) -> list[str]:
        return list(self._rows.keys())


class PreviewPanel(QFrame):
    """底部预览面板：全文 + 元信息 + 三个操作按钮；失败任务显示错误与重试。"""

    copyRequested = Signal()
    openFileRequested = Signal()
    openFolderRequested = Signal()
    retryRequested = Signal()
    installDepsRequested = Signal(str)
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(190)
        self.setMaximumHeight(320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self._title = ElidedLabel("")
        title_font = QFont(self._title.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        title_font.setPointSize(title_font.pointSize() + 1)
        self._title.setFont(title_font)
        self._meta = make_label("", "MetaLabel")
        self._close = make_button("收起", object_name="LinkButton")
        self._close.clicked.connect(self.closeRequested.emit)
        header.addWidget(self._title, 1)
        header.addWidget(self._meta)
        header.addWidget(self._close)
        layout.addLayout(header)

        self._text = QPlainTextEdit()
        self._text.setObjectName("PreviewText")
        self._text.setReadOnly(True)
        self._text.setPlaceholderText("转录全文显示在这里")
        layout.addWidget(self._text, 1)

        self._actions = QHBoxLayout()
        self._copy = make_button("复制全文", primary=True)
        self._open = make_button("打开文件")
        self._folder = make_button("打开所在文件夹")
        self._retry = make_button("重试")
        self._install = make_button("补装依赖")
        self._copy.clicked.connect(self.copyRequested.emit)
        self._open.clicked.connect(self.openFileRequested.emit)
        self._folder.clicked.connect(self.openFolderRequested.emit)
        self._retry.clicked.connect(self.retryRequested.emit)
        self._install.clicked.connect(self._emit_install)
        self._install_extra = ""
        for button in (self._copy, self._open, self._folder, self._retry, self._install):
            self._actions.addWidget(button)
        self._actions.addStretch(1)
        layout.addLayout(self._actions)

        self._retry.hide()
        self._install.hide()
        self.hide()

    def show_completed(self, task: TaskRecord) -> None:
        self._title.setText(task.file_name)
        language = language_display(task.result.language if task.result else None)
        estimated = bool(task.result and task.result.raw.get("estimated_timestamps"))
        meta = [
            language,
            f"{task.char_count} 字",
            f"音频 {paths.human_duration(task.duration)}",
            f"耗时 {paths.human_duration(task.elapsed_seconds)}",
            f"引擎 {_engine_display(task.engine_id)}",
        ]
        if estimated:
            meta.append("时间轴为估算")
        self._meta.setText(" · ".join(meta))
        self._text.setPlainText(task.text)
        self._show_only(self._copy, self._open, self._folder)
        self.show()

    def show_failed(self, task: TaskRecord) -> None:
        self._title.setText(f"失败：{task.file_name}")
        self._meta.setText(task.error or "任务失败")
        detail = task.error_detail or ""
        self._text.setPlainText((task.error or "任务失败") + ("\n\n" + detail if detail else ""))
        self._show_only(self._retry, self._folder)
        if task.recovery_extra:
            self._install_extra = task.recovery_extra
            self._install.setText(f"补装 extras[{task.recovery_extra}]")
            self._install.show()
        self.show()

    def show_history(self, title: str, meta: str, text: str) -> None:
        self._title.setText(title)
        self._meta.setText(meta)
        self._text.setPlainText(text)
        self._show_only(self._copy, self._open, self._folder)
        self.show()

    def text(self) -> str:
        return self._text.toPlainText()

    def _show_only(self, *buttons: QPushButton) -> None:
        for button in (self._copy, self._open, self._folder, self._retry, self._install):
            button.setVisible(button in buttons)

    def _emit_install(self) -> None:
        if self._install_extra:
            self.installDepsRequested.emit(self._install_extra)

    def set_open_enabled(self, enabled: bool) -> None:
        self._open.setEnabled(enabled)
        self._folder.setEnabled(enabled)


class SettingsBar(QFrame):
    """底部设置栏：引擎、输出目录、语言模式、SRT 开关。"""

    settingsChanged = Signal()
    installRequested = Signal(str)

    def __init__(
        self,
        *,
        engines: list[tuple[str, str, bool]],
        config,
        srt_available: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._config = config
        self._srt_available = srt_available

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(14)

        layout.addWidget(make_label("引擎", "MetaLabel"))
        self.engine_combo = make_combo()
        for engine_id, display_name, available in engines:
            suffix = "" if available else "（需补装依赖）"
            self.engine_combo.addItem(f"{display_name}{suffix}", engine_id)
        layout.addWidget(self.engine_combo, 2)

        layout.addWidget(make_label("输出目录", "MetaLabel"))
        self.output_button = make_button("")
        self.output_button.setObjectName("PathButton")
        self.output_button.setToolTip("点击选择输出目录")
        self.output_button.setMinimumWidth(240)
        self.output_button.clicked.connect(self._choose_output_dir)
        layout.addWidget(self.output_button, 2)

        layout.addWidget(make_label("语言", "MetaLabel"))
        self.language_combo = make_combo()
        for code, name in (("auto", "自动检测"), ("zh", "强制中文"), ("en", "强制英文"), ("ja", "强制日文")):
            self.language_combo.addItem(name, code)
        layout.addWidget(self.language_combo)

        srt_wrap = QHBoxLayout()
        srt_wrap.setSpacing(6)
        self.srt_label = make_label("SRT 时间轴", "MetaLabel")
        self.srt_switch = ToggleSwitch()
        srt_wrap.addWidget(self.srt_label)
        srt_wrap.addWidget(self.srt_switch)
        layout.addLayout(srt_wrap)
        layout.addStretch(1)

        self._install_hint = make_label("", "FaintLabel")
        layout.addWidget(self._install_hint)

        self._apply(config, srt_available)
        self.engine_combo.currentIndexChanged.connect(self._on_changed)
        self.language_combo.currentIndexChanged.connect(self._on_changed)
        self.srt_switch.checkedChanged.connect(self._on_srt_toggled)

    # ---- 状态 ------------------------------------------------------------
    def _apply(self, config, srt_available: bool) -> None:
        index = self.engine_combo.findData(config.engine_id)
        if index >= 0:
            self.engine_combo.setCurrentIndex(index)
        self.output_button.setText(self._short_path(str(config.resolved_output_dir())))
        lang_index = self.language_combo.findData(config.language_mode)
        if lang_index >= 0:
            self.language_combo.setCurrentIndex(lang_index)
        self.srt_switch.setChecked(bool(config.srt_enabled))
        self._srt_available = srt_available
        self._update_srt_state()

    def refresh(self, config, srt_available: bool) -> None:
        self._apply(config, srt_available)

    def refresh_engine_availability(self, engines: list[tuple[str, str, bool]]) -> None:
        current = self.engine_combo.currentData()
        self.engine_combo.blockSignals(True)
        self.engine_combo.clear()
        for engine_id, display_name, available in engines:
            suffix = "" if available else "（需补装依赖）"
            self.engine_combo.addItem(f"{display_name}{suffix}", engine_id)
        index = self.engine_combo.findData(current)
        if index >= 0:
            self.engine_combo.setCurrentIndex(index)
        self.engine_combo.blockSignals(False)

    def set_srt_available(self, available: bool) -> None:
        """外部（例如装完对齐器后）刷新 SRT 开关可用性。"""
        self._srt_available = available
        if not available:
            self.srt_switch.setChecked(False)
        self._update_srt_state()

    def _update_srt_state(self) -> None:
        enabled = self._srt_available
        self.srt_switch.setEnabled(enabled)
        self.srt_label.setEnabled(enabled)
        if enabled:
            self.srt_label.setToolTip("导出 .srt 字幕；无原生时间戳的引擎会自动启用对齐角色")
            self._install_hint.setText("")
        else:
            self.srt_label.setToolTip("当前引擎无原生时间戳且对齐器不可用，SRT 已禁用")
            self._install_hint.setText("对齐器缺失，SRT 不可用")
            self._install_hint.setStyleSheet(f"color: {COLORS['warning']}; font-size: 11px;")

    # ---- 交互 ------------------------------------------------------------
    def _choose_output_dir(self) -> None:
        start = str(self._config.resolved_output_dir())
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if chosen:
            self._config.output_dir = chosen
            self.output_button.setText(self._short_path(chosen))
            self.settingsChanged.emit()

    def _on_changed(self) -> None:
        engine_id = self.engine_combo.currentData()
        if engine_id:
            self._config.engine_id = engine_id
        language = self.language_combo.currentData()
        if language:
            self._config.language_mode = language
        self.settingsChanged.emit()

    def _on_srt_toggled(self, checked: bool) -> None:
        if not self._srt_available:
            self.srt_switch.setChecked(False)
            return
        self._config.srt_enabled = bool(checked)
        self.settingsChanged.emit()

    def _short_path(self, value: str) -> str:
        """把绝对路径压缩成"…\\末级目录\\父目录"的短形式。

        只保留路径尾部（对用户最有信息量），并限制总长度，避免按钮文字被裁切。
        """
        path = Path(value)
        parts = [part for part in path.parts if part not in (path.anchor,)]
        text = str(path) if len(parts) <= 2 else "…" + "\\" + "\\".join(parts[-2:])
        if len(text) <= 30:
            return text
        return text[:14] + "…" + text[-14:]


class HistorySidebar(QFrame):
    """可折叠历史侧栏：重新预览 / 定位 / 重新识别 / 删除。"""

    previewRequested = Signal(str)
    locateRequested = Signal(str)
    retryRequested = Signal(str)
    deleteRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HistorySidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(268)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(make_label("历史记录", "SubtitleLabel"))
        header.addStretch(1)
        self._count = make_label("0", "FaintLabel")
        header.addWidget(self._count)
        layout.addLayout(header)
        layout.addWidget(make_label("单击重新预览，右键更多操作", "FaintLabel"))

        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_item_clicked)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self._list, 1)

        self._empty = make_label("完成的任务会出现在这里", "FaintLabel")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty)

    def refresh(self, entries) -> None:  # type: ignore[no-untyped-def]
        self._list.clear()
        self._count.setText(str(len(entries)))
        self._empty.setVisible(not entries)
        for entry in entries:
            when = time.strftime("%m-%d %H:%M", time.localtime(entry.finished_at or entry.queued_at))
            icon = _MEDIA_ICON.get(entry.media_kind, "🎵")
            language = language_display(entry.language)
            text = (
                f"{icon} {entry.file_name}\n"
                f"{when} · {paths.human_duration(entry.duration)} · {language} · {entry.char_count} 字"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, entry.id)
            item.setToolTip(entry.source_path)
            self._list.addItem(item)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        self.previewRequested.emit(str(item.data(Qt.ItemDataRole.UserRole)))

    def _on_context_menu(self, point: QPoint) -> None:
        item = self._list.itemAt(point)
        if item is None:
            return
        entry_id = str(item.data(Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        menu.addAction("重新打开预览", lambda: self.previewRequested.emit(entry_id))
        menu.addAction("定位输出文件", lambda: self.locateRequested.emit(entry_id))
        menu.addAction("重新识别", lambda: self.retryRequested.emit(entry_id))
        menu.addSeparator()
        menu.addAction("删除记录", lambda: self.deleteRequested.emit(entry_id))
        menu.exec(self._list.mapToGlobal(point))
