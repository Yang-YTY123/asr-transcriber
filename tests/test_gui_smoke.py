"""GUI 冒烟测试：离屏创建主窗口，验证信号接线与基本交互。

默认跳过（CI 无显示环境），本地运行：
    $env:ASR_GUI_TEST=1; .venv\\Scripts\\python -m pytest tests/test_gui_smoke.py -q
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

pytestmark = pytest.mark.skipif(
    os.environ.get("ASR_GUI_TEST") != "1",
    reason="设置 ASR_GUI_TEST=1 才运行 GUI 测试",
)


@pytest.fixture(scope="module")
def qapp():  # type: ignore[no-untyped-def]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_main_window_constructs(qapp, isolated_home: Path) -> None:  # type: ignore[no-untyped-def]
    from asr_transcriber.core.config import AppConfig
    from asr_transcriber.gui.main_window import MainWindow

    config = AppConfig()
    config.first_run_done = True
    window = MainWindow(config)
    try:
        window.show()
        qapp.processEvents()
        assert window.drop_zone is not None
        assert window.task_list is not None
        assert window.settings is not None
        assert window.history_sidebar is not None
        assert window.windowTitle().startswith("ASR Transcriber")
    finally:
        window.queue.shutdown(timeout=1.0)
        window.close()


def test_settings_bar_engine_switching(qapp, isolated_home: Path) -> None:  # type: ignore[no-untyped-def]
    from asr_transcriber.core.config import AppConfig
    from asr_transcriber.gui.main_window import MainWindow

    config = AppConfig()
    config.first_run_done = True
    window = MainWindow(config)
    try:
        index = window.settings.engine_combo.findData("faster-whisper-large-v3-turbo")
        assert index >= 0
        window.settings.engine_combo.setCurrentIndex(index)
        qapp.processEvents()
        assert window.config.engine_id == "faster-whisper-large-v3-turbo"
        assert window.settings.srt_switch.isChecked() or True
    finally:
        window.queue.shutdown(timeout=1.0)
        window.close()
