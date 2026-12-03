"""对话框：首次启动自检向导、依赖安装、日志查看。"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from asr_transcriber.core import paths
from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.logging_setup import LOG_BUS
from asr_transcriber.gui.flunet import COLORS, make_button, make_label
from asr_transcriber.services import deps, selfcheck

log = logging.getLogger(__name__)

_STATUS_MARK = {"ok": "✓", "warn": "!", "fail": "✕", "running": "…"}
_STATUS_COLOR = {
    "ok": COLORS["success"],
    "warn": COLORS["warning"],
    "fail": COLORS["error"],
    "running": COLORS["accent"],
}


class _CheckThread(QThread):
    updated = Signal(object)
    finishedAll = Signal(object)

    def __init__(self, config: AppConfig, deep: bool) -> None:
        super().__init__()
        self.config = config
        self.deep = deep

    def run(self) -> None:  # pragma: no cover - GUI 线程
        try:
            results = selfcheck.run_checks(self.config, deep_models=self.deep, listener=self.updated.emit)
            self.finishedAll.emit(results)
        except Exception as exc:
            log.exception("自检线程异常")
            self.finishedAll.emit([selfcheck.CheckResult("fatal", tr("自检"), "fail", str(exc))])


class _RepairThread(QThread):
    progress = Signal(str, float, str)
    done = Signal(object)

    def __init__(self, action: str, config: AppConfig) -> None:
        super().__init__()
        self.action = action
        self.config = config

    def run(self) -> None:  # pragma: no cover - GUI 线程
        def on_progress(check_id: str, fraction: float, message: str) -> None:
            self.progress.emit(check_id, fraction, message)

        try:
            result = selfcheck.repair(self.action, self.config, on_progress)
        except Exception as exc:
            log.exception("修复线程异常")
            result = selfcheck.RepairResult(False, str(exc))
        self.done.emit(result)


class _CheckRow(QFrame):
    """自检结果的一行。"""

    repairRequested = Signal(str)

    def __init__(self, result: selfcheck.CheckResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.check_id = result.check_id
        self._action = result.repair_action

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(10)

        self._mark = QLabel("…")
        self._mark.setFixedWidth(20)
        self._mark.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self._mark.setStyleSheet(f"color: {_STATUS_COLOR['running']}; font-size: 16px; font-weight: 700;")
        outer.addWidget(self._mark)

        center = QVBoxLayout()
        center.setSpacing(3)
        self._title = make_label(result.title)
        title_font = self._title.font()
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title.setFont(title_font)
        self._detail = make_label(result.detail, "MetaLabel", wrap=True)
        self._detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        center.addWidget(self._title)
        center.addWidget(self._detail)
        outer.addLayout(center, 1)

        self._button = make_button(result.repair_label or tr("修复"))
        self._button.setVisible(bool(result.repair_action))
        self._button.clicked.connect(lambda: self.repairRequested.emit(self.check_id))
        outer.addWidget(self._button, 0, Qt.AlignmentFlag.AlignTop)

        self.update_result(result)

    def update_result(self, result: selfcheck.CheckResult) -> None:
        self.check_id = result.check_id
        self._mark.setText(_STATUS_MARK.get(result.status, "?"))
        self._mark.setStyleSheet(
            f"color: {_STATUS_COLOR.get(result.status, COLORS['muted'])}; font-size: 16px; font-weight: 700;"
        )
        self._title.setText(result.title)
        self._detail.setText(result.detail)
        self._action = result.repair_action
        self._button.setVisible(bool(result.repair_action))
        self._button.setText(result.repair_label or tr("修复"))

    def set_running(self, text: str) -> None:
        self._mark.setText(_STATUS_MARK["running"])
        self._mark.setStyleSheet(f"color: {_STATUS_COLOR['running']}; font-size: 16px; font-weight: 700;")
        self._detail.setText(text)
        self._button.setEnabled(False)

    def set_idle(self) -> None:
        self._button.setEnabled(True)


class SelfCheckDialog(QDialog):
    """首次启动自检向导：逐项检测 + 一键修复。"""

    def __init__(self, config: AppConfig, *, deep: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("环境自检"))
        self.resize(780, 600)
        self.config = config
        self._rows: dict[str, _CheckRow] = {}
        self._thread: _CheckThread | None = None
        self._repair_thread: _RepairThread | None = None
        self._results: list[selfcheck.CheckResult] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(make_label(tr("环境自检"), "TitleLabel"))
        header.addStretch(1)
        self._deep_button = make_button(tr("深度校验 (sha256)"))
        self._deep_button.setCheckable(True)
        self._deep_button.setChecked(deep)
        header.addWidget(self._deep_button)
        layout.addLayout(header)
        layout.addWidget(
            make_label(
                tr(
                    "检测 ffmpeg、PyTorch/CUDA、引擎依赖、模型权重完整性（sha256）与输出目录。"
                    "每一项都可以在此一键修复，不需要打开命令行。"
                ),
                "SubtitleLabel",
                wrap=True,
            )
        )

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._container = QWidget()
        self._container.setObjectName("RootWidget")
        self._rows_layout = QVBoxLayout(self._container)
        self._rows_layout.setContentsMargins(0, 0, 6, 0)
        self._rows_layout.setSpacing(8)
        self._rows_layout.addStretch(1)
        self._scroll.setWidget(self._container)
        layout.addWidget(self._scroll, 1)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setFixedHeight(4)
        self._progress.setTextVisible(False)
        self._progress.hide()
        layout.addWidget(self._progress)

        self._status = make_label(tr("准备开始…"), "MetaLabel", wrap=True)
        layout.addWidget(self._status)

        buttons = QHBoxLayout()
        self._rerun = make_button(tr("重新检测"))
        self._rerun.clicked.connect(self.start_checks)
        self._close = make_button(tr("关闭"), primary=True)
        self._close.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(self._rerun)
        buttons.addWidget(self._close)
        layout.addLayout(buttons)

    # ---- 检测 ------------------------------------------------------------
    def start_checks(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            return
        for row in self._rows.values():
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
        self._results = []
        self._deep_button.setEnabled(False)
        self._rerun.setEnabled(False)
        self._progress.show()
        self._status.setText(tr("正在检测…"))
        self._thread = _CheckThread(self.config, self._deep_button.isChecked())
        self._thread.updated.connect(self._on_check_updated)
        self._thread.finishedAll.connect(self._on_checks_finished)
        self._thread.start()

    def _on_check_updated(self, result: selfcheck.CheckResult) -> None:
        row = self._rows.get(result.check_id)
        if row is None:
            row = _CheckRow(result)
            row.repairRequested.connect(self._on_repair_requested)
            self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
            self._rows[result.check_id] = row
        else:
            row.update_result(result)
        self._status.setText(tr("检测中：{title}", title=result.title))

    def _on_checks_finished(self, results: list[selfcheck.CheckResult]) -> None:
        self._results = results
        self._progress.hide()
        self._deep_button.setEnabled(True)
        self._rerun.setEnabled(True)
        self._status.setText(selfcheck.summary(results))
        failed = [r for r in results if r.blocking]
        if failed:
            first = failed[0]
            log.warning("自检发现 %d 项需要修复，第一项：%s", len(failed), first.title)

    # ---- 修复 ------------------------------------------------------------
    def _on_repair_requested(self, check_id: str) -> None:
        result = next((item for item in self._results if item.check_id == check_id), None)
        if result is None or not result.repair_action:
            return
        row = self._rows.get(check_id)
        if row is not None:
            row.set_running(tr("正在执行：{label}…", label=result.repair_label))
        self._progress.setRange(0, 100)
        self._progress.setValue(5)
        self._progress.show()
        self._rerun.setEnabled(False)
        self._repair_thread = _RepairThread(result.repair_action, self.config)
        self._repair_thread.progress.connect(self._on_repair_progress)
        self._repair_thread.done.connect(self._on_repair_done)
        self._repair_thread.start()

    def _on_repair_progress(self, check_id: str, fraction: float, message: str) -> None:
        self._progress.setValue(int(max(0.0, min(1.0, fraction)) * 100))
        self._status.setText(message[:160])

    def _on_repair_done(self, result: selfcheck.RepairResult) -> None:
        self._progress.hide()
        self._rerun.setEnabled(True)
        self._status.setText((tr("修复成功：") if result.ok else tr("修复失败：")) + result.message.splitlines()[0][:200])
        for row in self._rows.values():
            row.set_idle()
        log.info("修复完成（%s）：%s", result.ok, result.message[:200])
        QTimer.singleShot(400, self.start_checks)

    def exec_check(self) -> int:
        self.start_checks()
        return self.exec()


class InstallDialog(QDialog):
    """依赖安装进度对话框：实时显示安装日志（后台线程通过信号更新 UI）。"""

    logArrived = Signal(str)
    installDone = Signal(object)

    def __init__(self, extra: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("安装依赖 extras[{extra}]", extra=extra))
        self.resize(760, 480)
        self.extra = extra
        self.ok = False
        self._thread: threading.Thread | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(make_label(tr("正在安装 extras[{extra}]", extra=extra), "SubtitleLabel"))
        layout.addWidget(
            make_label(
                tr(
                    "安装命令由程序自动生成并执行（uv 优先，pip 兜底），源使用国内镜像。"
                    "首次安装会下载较多依赖，请保持网络畅通。"
                ),
                "FaintLabel",
                wrap=True,
            )
        )
        self._log = QPlainTextEdit()
        self._log.setObjectName("LogText")
        self._log.setReadOnly(True)
        layout.addWidget(self._log, 1)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setFixedHeight(5)
        self._progress.setTextVisible(False)
        layout.addWidget(self._progress)

        buttons = QHBoxLayout()
        self._status = make_label(tr("准备中…"), "MetaLabel")
        buttons.addWidget(self._status, 1)
        self._close = make_button(tr("关闭"), primary=True)
        self._close.setEnabled(False)
        self._close.clicked.connect(self.accept)
        buttons.addWidget(self._close)
        layout.addLayout(buttons)

        self.logArrived.connect(self._log.appendPlainText)
        self.installDone.connect(self._on_finished)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="install-deps", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        result = deps.install_extra(self.extra, on_output=self.logArrived.emit)
        self.ok = result.ok
        self.installDone.emit(result)

    def _on_finished(self, result: deps.InstallResult) -> None:
        self._progress.hide()
        self._close.setEnabled(True)
        if result.ok:
            self._status.setText(tr("安装完成 ✓"))
            self._status.setStyleSheet(f"color: {COLORS['success']};")
        else:
            self._status.setText(tr("安装失败：") + (result.error or tr("未知错误")))
            self._status.setStyleSheet(f"color: {COLORS['error']};")
            self._log.appendPlainText(tr("\n[失败] ") + (result.output_tail or result.error))


class LogDialog(QDialog):
    """运行日志查看器（日志可能来自任意线程，经信号回主线程追加）。"""

    logArrived = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("运行日志"))
        self.resize(900, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(make_label(tr("运行日志"), "SubtitleLabel"))
        header.addStretch(1)
        open_folder = make_button(tr("打开日志文件夹"))
        open_folder.clicked.connect(lambda: self._open_folder())
        header.addWidget(open_folder)
        layout.addLayout(header)

        self._text = QPlainTextEdit()
        self._text.setObjectName("LogText")
        self._text.setReadOnly(True)
        self._text.setPlainText("\n".join(LOG_BUS.lines()) or tr("暂无日志"))
        layout.addWidget(self._text, 1)
        layout.addWidget(make_label(str(paths.log_dir() / "asr-transcriber.log"), "FaintLabel"))

        self._subscribed = False
        self.logArrived.connect(self._text.appendPlainText)
        LOG_BUS.subscribe(self._on_log)
        self._subscribed = True

    def _on_log(self, line: str) -> None:
        self.logArrived.emit(line)

    def _open_folder(self) -> None:
        try:
            from asr_transcriber.services import outputs

            outputs.reveal_in_explorer(paths.log_dir() / "asr-transcriber.log")
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._subscribed:
            LOG_BUS.unsubscribe(self._on_log)
            self._subscribed = False
        super().closeEvent(event)


class AddModelDialog(QDialog):
    """添加自定义模型：Hugging Face 仓库或本地目录。"""

    modelAdded = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from asr_transcriber.engines import registry

        self._specs = registry.list_specs()
        self.setWindowTitle(tr("添加自定义模型"))
        self.setMinimumWidth(560)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        hint = make_label(
            tr(
                "只支持已有适配器家族的新型号（例如 Qwen3-ASR 系列、faster-whisper 系列）。\n"
                "全新架构需要先扩展适配器，本对话框不会创建推理代码。"
            ),
            "FaintLabel",
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addWidget(make_label(tr("显示名称（可留空）"), "MetaLabel"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(tr("例如 Qwen3-ASR-0.6B-本地"))
        layout.addWidget(self.name_edit)

        layout.addWidget(make_label(tr("所属家族"), "MetaLabel"))
        self.family_combo = QComboBox()
        seen: set[tuple[str, str]] = set()
        for spec in self._specs:
            key = (spec.family, spec.adapter)
            if key in seen:
                continue
            seen.add(key)
            label = f"{spec.localized_name}（{spec.adapter}）"
            self.family_combo.addItem(label, spec.engine_id)
        layout.addWidget(self.family_combo)

        layout.addWidget(make_label(tr("模型来源"), "MetaLabel"))
        source_row = QHBoxLayout()
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText(tr("组织名/模型名 或 本地模型目录"))
        self._browse_button = make_button(tr("选择目录…"))
        self._browse_button.clicked.connect(self._browse)
        source_row.addWidget(self.source_edit, 1)
        source_row.addWidget(self._browse_button)
        layout.addLayout(source_row)

        self.hf_radio = QRadioButton(tr("Hugging Face 仓库 ID"))
        self.local_radio = QRadioButton(tr("本地模型目录"))
        self.hf_radio.setChecked(True)
        self.hf_radio.toggled.connect(self._sync_source_mode)
        layout.addWidget(self.hf_radio)
        layout.addWidget(self.local_radio)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(f"color: {COLORS['error']};")
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._cancel_button = make_button(tr("取消"))
        self._ok_button = make_button(tr("校验并添加"))
        self._ok_button.setObjectName("PrimaryButton")
        self._cancel_button.clicked.connect(self.reject)
        self._ok_button.clicked.connect(self._submit)
        buttons.addWidget(self._cancel_button)
        buttons.addWidget(self._ok_button)
        layout.addLayout(buttons)
        self._sync_source_mode()

    def _sync_source_mode(self) -> None:
        is_local = self.local_radio.isChecked()
        self._browse_button.setVisible(is_local)
        self.source_edit.setPlaceholderText(
            tr("本地模型目录") if is_local else tr("组织名/模型名，例如 Qwen/Qwen3-ASR-0.6B")
        )

    def _browse(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        directory = QFileDialog.getExistingDirectory(self, tr("选择模型目录"))
        if directory:
            self.source_edit.setText(directory)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _submit(self) -> None:
        from asr_transcriber.services import custom_models

        self.error_label.setVisible(False)
        self._ok_button.setEnabled(False)
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            info = custom_models.add_custom_model(
                base_engine_id=str(self.family_combo.currentData()),
                source=self.source_edit.text(),
                is_local=self.local_radio.isChecked(),
                display_name=self.name_edit.text(),
            )
        except custom_models.CustomModelError as exc:
            self._show_error(str(exc))
            return
        except Exception as exc:  # pragma: no cover - 防御性兜底
            log.exception("添加自定义模型失败")
            self._show_error(tr("添加失败：{error}", error=exc))
            return
        finally:
            self._ok_button.setEnabled(True)
            self.unsetCursor()
        self.modelAdded.emit(info.engine_id)
        self.accept()
