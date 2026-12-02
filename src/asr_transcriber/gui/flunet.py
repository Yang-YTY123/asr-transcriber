"""qfluentwidgets 兼容层：统一控件创建与深色主题，避免版本差异散落各处。

本项目以 qfluentwidgets 为主；万一用户环境里它缺失或导入失败，
仍然能退回到纯 PySide6 + QSS，保证软件可用。
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QWidget,
)

log = logging.getLogger(__name__)

try:  # pragma: no cover - 取决于安装
    from qfluentwidgets import Theme as FluentTheme
    from qfluentwidgets import setTheme as fluent_set_theme

    HAS_FLUENT = True
except Exception as exc:  # pragma: no cover
    FluentTheme = None  # type: ignore[assignment]
    fluent_set_theme = None  # type: ignore[assignment]
    HAS_FLUENT = False
    log.warning("qfluentwidgets 不可用，回退到内置样式：%s", exc)


COLORS = {
    "bg": "#1b1c20",
    "panel": "#23242a",
    "panel_alt": "#2a2b32",
    "border": "#34353d",
    "text": "#e9e9ee",
    "muted": "#9a9ba6",
    "faint": "#6f7079",
    "accent": "#4f9dff",
    "accent_dim": "#2f6db5",
    "success": "#41c46a",
    "warning": "#f0b429",
    "error": "#f05b5b",
    "queued": "#8b8c96",
}

QSS = """
QWidget {
    color: %(text)s;
    font-family: "Microsoft YaHei UI", "Segoe UI", "Noto Sans CJK SC", sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog { background: %(bg)s; }
#RootWidget { background: %(bg)s; }
#Card {
    background: %(panel)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
}
#PreviewPanel {
    background: %(panel)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
}
#HistorySidebar {
    background: %(panel)s;
    border-left: 1px solid %(border)s;
}
#DropZone {
    background: %(panel)s;
    border: 2px dashed %(border)s;
    border-radius: 14px;
}
#DropZone[dragActive="true"] {
    border-color: %(accent)s;
    background: #262b36;
}
#TaskRow {
    background: %(panel)s;
    border: 1px solid %(border)s;
    border-radius: 10px;
}
#TaskRow:hover {
    border-color: #4a4b56;
    background: %(panel_alt)s;
}
#TaskRow[status="completed"] { border-left: 3px solid %(success)s; }
#TaskRow[status="failed"] { border-left: 3px solid %(error)s; }
#TaskRow[status="transcribing"] { border-left: 3px solid %(accent)s; }
#TaskRow[status="preprocessing"] { border-left: 3px solid %(accent_dim)s; }
#TaskRow[status="queued"] { border-left: 3px solid %(queued)s; }
#TaskRow[status="cancelled"] { border-left: 3px solid %(faint)s; }
#TaskRow[selected="true"] { border: 1px solid %(accent)s; }
#HistoryItem {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}
#HistoryItem:hover {
    background: %(panel_alt)s;
    border-color: %(border)s;
}
#HistoryName { font-size: 13px; font-weight: 600; }
#HistoryClear {
    background: transparent;
    border: none;
    border-radius: 6px;
}
#HistoryClear:hover { background: %(panel_alt)s; }

#TitleLabel { font-size: 20px; font-weight: 600; }
#SubtitleLabel { color: %(muted)s; font-size: 12px; }
#MetaLabel { color: %(muted)s; font-size: 12px; }
#FaintLabel { color: %(faint)s; font-size: 11px; }
#StatusLabel { font-size: 12px; font-weight: 600; }
#DropTitle { font-size: 16px; font-weight: 600; }
#DropHint { color: %(muted)s; font-size: 12px; }
#DropIcon { font-size: 34px; }
#PreviewText {
    background: %(bg)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: %(accent_dim)s;
}
#LogText {
    background: #14151a;
    border: 1px solid %(border)s;
    border-radius: 8px;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 12px;
}
QPlainTextEdit {
    background: %(bg)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 6px;
}
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
#HistoryScroll > QWidget > QWidget { background: transparent; }
#TaskScroll > QWidget > QWidget { background: transparent; }
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #3f404a;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: #4d4e5a; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #3f404a; border-radius: 5px; min-width: 24px; }
QProgressBar#TaskProgress {
    background: #33343d;
    border: none;
    border-radius: 3px;
    height: 6px;
    text-align: center;
    color: transparent;
}
QProgressBar#TaskProgress::chunk {
    background: %(accent)s;
    border-radius: 3px;
}
QProgressBar#TaskProgress[status="completed"]::chunk { background: %(success)s; }
QComboBox {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
    padding: 4px 10px;
    min-height: 22px;
}
QComboBox:hover { border-color: %(accent_dim)s; }
QComboBox QAbstractItemView {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    selection-background-color: %(accent_dim)s;
    outline: 0;
}
QPushButton {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
    padding: 5px 12px;
}
QPushButton:hover { border-color: %(accent_dim)s; background: #32333c; }
QPushButton:disabled { color: %(faint)s; background: #26272d; }
QPushButton#PrimaryButton {
    background: %(accent)s;
    color: #0d1117;
    border: none;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover { background: #6cb0ff; }
QPushButton#DangerButton { color: %(error)s; }
QPushButton#LinkButton {
    background: transparent;
    border: none;
    color: %(accent)s;
    padding: 2px 6px;
}
QPushButton#LinkButton:hover { color: #7cc0ff; }
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 8px;
}
QToolButton:hover { background: %(panel_alt)s; border-color: %(border)s; }
QCheckBox { color: %(text)s; }
QListWidget {
    background: transparent;
    border: none;
    outline: 0;
}
QListWidget::item {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 6px;
    margin: 3px 0;
}
QListWidget::item:selected {
    border-color: %(accent)s;
    background: #2b3140;
}
QMenu {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    padding: 4px;
}
QMenu::item { padding: 5px 18px; border-radius: 4px; }
QMenu::item:selected { background: %(accent_dim)s; }
QSplitter::handle { background: transparent; }
QStatusBar {
    background: %(panel)s;
    border-top: 1px solid %(border)s;
    color: %(muted)s;
}
QStatusBar::item { border: none; }
""" % COLORS  # noqa: UP031  (QSS 里 % 占位比 f-string 可读得多)


def apply_theme(dark: bool = True) -> None:
    """设置 Fluent 主题（qfluentwidgets 存在时）。"""
    if HAS_FLUENT and fluent_set_theme is not None:
        try:
            fluent_set_theme(FluentTheme.DARK if dark else FluentTheme.LIGHT)
        except Exception as exc:  # pragma: no cover
            log.warning("设置 Fluent 主题失败：%s", exc)


def app_qss(dark: bool = True) -> str:
    return QSS


# ---- 控件工厂 -------------------------------------------------------------
def make_label(text: str = "", object_name: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if object_name:
        label.setObjectName(object_name)
    label.setWordWrap(wrap)
    return label


def make_button(text: str, *, primary: bool = False, object_name: str = "") -> QPushButton:
    if HAS_FLUENT:
        try:
            from qfluentwidgets import PrimaryPushButton, PushButton

            button: QPushButton = PrimaryPushButton(text) if primary else PushButton(text)
        except Exception:  # pragma: no cover
            button = QPushButton(text)
    else:
        button = QPushButton(text)
    if primary:
        button.setCursor(Qt.CursorShape.PointingHandCursor)
    if object_name:
        button.setObjectName(object_name)
    return button


class ToggleSwitch(QWidget):
    """统一开关：优先 qfluentwidgets.SwitchButton，缺失时退回 QCheckBox。"""

    checkedChanged = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._native: QCheckBox | None = None
        self._fluent = None
        if HAS_FLUENT:
            try:
                from qfluentwidgets import SwitchButton

                self._fluent = SwitchButton()
                # 开关用颜色表达状态即可，去掉 On/Off 文字避免挤占设置栏布局。
                self._fluent.setOnText("")
                self._fluent.setOffText("")
                self._fluent.setChecked(checked)
                self._fluent.setFixedWidth(44)
                self._fluent.checkedChanged.connect(self.checkedChanged.emit)
                layout.addWidget(self._fluent)
                return
            except Exception as exc:  # pragma: no cover
                log.debug("SwitchButton 不可用：%s", exc)
        self._native = QCheckBox()
        self._native.setChecked(checked)
        self._native.toggled.connect(self.checkedChanged.emit)
        layout.addWidget(self._native)

    def isChecked(self) -> bool:
        if self._fluent is not None:
            return bool(self._fluent.isChecked())
        assert self._native is not None
        return self._native.isChecked()

    def setChecked(self, value: bool) -> None:
        if self._fluent is not None:
            self._fluent.setChecked(bool(value))
        elif self._native is not None:
            self._native.setChecked(bool(value))

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        if self._fluent is not None:
            self._fluent.setEnabled(enabled)
        elif self._native is not None:
            self._native.setEnabled(enabled)


def make_combo(parent: QWidget | None = None) -> QComboBox:
    combo = QComboBox(parent)
    combo.setMinimumHeight(30)
    return combo


def make_progress_bar() -> QProgressBar:
    bar = QProgressBar()
    bar.setObjectName("TaskProgress")
    bar.setRange(0, 100)
    bar.setValue(0)
    bar.setTextVisible(False)
    bar.setFixedHeight(6)
    return bar


def separator() -> QWidget:
    line = QWidget()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {COLORS['border']};")
    return line
