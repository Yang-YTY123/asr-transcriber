"""GUI 入口：初始化环境、主题与主窗口。"""

from __future__ import annotations

import logging
import sys

from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.env import configure_hf_environment
from asr_transcriber.core.logging_setup import setup_logging

log = logging.getLogger(__name__)


def _make_icon():  # type: ignore[no-untyped-def]
    """用代码画一个应用图标，避免依赖外部资源文件。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#4f9dff"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)
    painter.setPen(QColor("#0d1117"))
    font = QFont("Segoe UI", 24)
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "ASR")
    painter.end()
    return QIcon(pixmap)


def create_app(argv: list[str] | None = None):  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QApplication

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("ASR Transcriber")
    app.setOrganizationName("asr-transcriber")
    app.setApplicationDisplayName("ASR Transcriber")

    from asr_transcriber.gui.flunet import app_qss, apply_theme

    config = AppConfig.load()
    apply_theme(dark=config.theme != "light")
    app.setStyleSheet(app_qss(dark=config.theme != "light"))
    app.setWindowIcon(_make_icon())
    return app, config


def main(argv: list[str] | None = None) -> int:
    """GUI 主函数；返回进程退出码。"""
    config = AppConfig.load()
    from asr_transcriber.core.i18n import apply_language, tr

    if apply_language(config):
        # 首次判定结果立即落盘：重装/删配置才会再次跟随系统语言
        config.save()
    configure_hf_environment(
        model_dir=config.resolved_model_dir(),
        endpoint=config.hf_endpoint,
    )
    setup_logging(level=config.log_level_num())
    log.info("启动 ASR Transcriber GUI")

    app, config = create_app(argv)

    from asr_transcriber.gui.main_window import MainWindow

    window = MainWindow(config)
    window.show()

    def _excepthook(exc_type, exc_value, exc_tb):  # type: ignore[no-untyped-def]
        log.error("未捕获异常", exc_info=(exc_type, exc_value, exc_tb))
        try:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.critical(
                window,
                tr("程序出错"),
                tr("{name}: {error}\n\n详细信息已写入日志文件。", name=exc_type.__name__, error=exc_value),
            )
        except Exception:  # pragma: no cover
            pass

    sys.excepthook = _excepthook
    return int(app.exec())


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
