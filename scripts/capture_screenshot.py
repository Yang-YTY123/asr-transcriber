"""离屏渲染主窗口截图，用于 README（无需真实显示器）。

用法：
    .venv\\Scripts\\python scripts/capture_screenshot.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ASR_TRANSCRIBER_HOME", tempfile.mkdtemp(prefix="asr-shot-home-"))
os.environ.setdefault("ASR_TRANSCRIBER_OUTPUT_DIR", str(Path(tempfile.mkdtemp(prefix="asr-shot-out-"))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from asr_transcriber.core import paths  # noqa: E402
from asr_transcriber.core.config import AppConfig  # noqa: E402
from asr_transcriber.core.models import (  # noqa: E402
    Segment,
    TaskRecord,
    TaskStatus,
    TranscriptResult,
)

# 截图里展示的“示例媒体”用相对路径，避免任何绝对路径写死；界面只显示文件名。
SAMPLE_ROOT = Path("示例媒体")
OUTPUT_ROOT = Path("示例输出")

SAMPLE_TEXT = """现在是二零二六年十二月二日，星期三，下午两点十五分。
请在今天下午三点半，把编号为四七二九的文件送到五楼五零三房间。
这个项目的预算是一百二十八万元，比去年增长了百分之三十七点五。
下面是一段绕口令：四是四，十是十，十四是十四，四十是四十。
中英文混合测试：我们下午两点开一个线上 meeting，讨论 API 的 latency 和 GPU 的 memory 使用情况。
测试到此结束，感谢大家的配合。"""


def _task(
    name: str,
    status: TaskStatus,
    *,
    media_kind: str = "video",
    duration: float = 62.0,
    engine: str = "qwen3-asr-1.7b",
    progress: float = 0.0,
    processed: float = 0.0,
    text: str = "",
    error: str | None = None,
    minutes_ago: int = 1,
) -> TaskRecord:
    task = TaskRecord(
        source_path=SAMPLE_ROOT / name,
        engine_id=engine,
        media_kind=media_kind,  # type: ignore[arg-type]
        duration=duration,
        status=status,
        progress=progress,
        processed_seconds=processed,
        queued_at=time.time() - minutes_ago * 60,
    )
    if status not in (TaskStatus.QUEUED,):
        task.started_at = task.queued_at + 3
    if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
        task.finished_at = task.started_at + 41 if task.started_at else None
    if text:
        task.result = TranscriptResult(
            segments=[Segment(line) for line in text.splitlines()],
            language="zh",
            engine_id=engine,
            has_timestamps=True,
        )
        task.output_txt = OUTPUT_ROOT / f"{Path(name).stem}.txt"
        task.output_srt = OUTPUT_ROOT / f"{Path(name).stem}.srt"
    task.error = error
    return task


def main() -> int:
    from asr_transcriber.gui.flunet import app_qss, apply_theme
    from asr_transcriber.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    apply_theme(dark=True)
    app.setStyleSheet(app_qss(dark=True))

    config = AppConfig()
    config.first_run_done = True
    config.theme = "dark"

    from asr_transcriber.core import i18n
    from asr_transcriber.core.i18n import tr

    shot_language = os.environ.get("ASR_SHOT_LANG", "zh").strip().lower()
    i18n.set_language("en" if shot_language.startswith("en") else "zh")
    config.ui_language = i18n.language()

    # 截图使用真实的默认输出目录（Documents 下），避免展示临时路径
    os.environ.pop("ASR_TRANSCRIBER_OUTPUT_DIR", None)
    config.output_dir = str(paths.default_output_dir())

    window = MainWindow(config)
    window.resize(1280, 820)
    window.show()

    # 状态栏展示真实设备信息，而不是"检测中…"
    try:
        from asr_transcriber.core.device import detect_device

        window._on_device_ready(detect_device("auto"))
    except Exception:  # pragma: no cover - 截图脚本的展示兜底
        pass

    english = i18n.language() == "en"
    completed = _task(
        "Product-Sync-2026-12-02.mp4" if english else "产品周会-2026-12-02.mp4",
        TaskStatus.COMPLETED,
        text=SAMPLE_TEXT,
        duration=62.0,
        progress=1.0,
        processed=62.0,
        minutes_ago=6,
    )
    transcribing = _task(
        "Interview-Zhang.m4a" if english else "访谈录音-张工.m4a",
        TaskStatus.TRANSCRIBING,
        media_kind="audio",
        duration=754.0,
        progress=0.42,
        processed=316.0,
        minutes_ago=1,
    )
    queued = _task(
        "English-Course-Week12.mp3" if english else "英文课程-Week12.mp3",
        TaskStatus.QUEUED,
        media_kind="audio",
        duration=1830.0,
        engine="faster-whisper-large-v3-turbo",
        minutes_ago=0,
    )
    failed = _task(
        "Broken-Recording.mkv" if english else "损坏的录像.mkv",
        TaskStatus.FAILED,
        error=tr("抽取音轨失败（文件可能没有可解码的音轨）"),
        duration=0.0,
        minutes_ago=4,
    )

    for task in (completed, transcribing, queued, failed):
        window._on_task_changed(task)

    # 让历史侧栏也有内容，截图更接近真实使用状态
    window.history.add_task(completed)
    window._refresh_history()
    window._open_task_preview(completed.id)
    # 等进度条动画走完再截图，避免截到动画第一帧（看起来像进度条没动）
    deadline = time.time() + 1.2
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)

    out_dir = ROOT / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / ("main-window-en.png" if i18n.language() == "en" else "main-window.png")
    pixmap = window.grab()
    pixmap.save(str(target), "PNG")
    print(f"已保存截图：{target}（{pixmap.width()}x{pixmap.height()}）")

    window.queue.shutdown(timeout=1.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

