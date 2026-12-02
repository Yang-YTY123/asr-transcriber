r"""在真实 GUI 里跑一次 3 分钟视频转写，并按固定间隔截图，验证进度是否持续推进。

用法::

    .venv\Scripts\python.exe scripts\capture_progress_frames.py --input 视频.mp4

脚本会打开真实主窗口（Windows 原生平台插件，保证中文字体正常），把视频加入队列，
每 ``--interval`` 秒截一张整窗图并记录任务行的状态/百分比/已处理秒数。任务结束后
再等两帧退出。帧图片写到 ``--frames-dir``（默认 .tools/progress-frames，已被
.gitignore 排除），事件记录写到 ``--report``，便于生成对照图与写入 README。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GUI 进度截图")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--interval", type=float, default=4.0)
    parser.add_argument("--frames-dir", type=Path, default=ROOT / ".tools" / "progress-frames")
    parser.add_argument("--report", type=Path, default=ROOT / "docs" / "testing" / "gui-progress.json")
    parser.add_argument("--max-seconds", type=float, default=600.0)
    args = parser.parse_args(argv)

    source = args.input.expanduser().resolve()
    if not source.is_file():
        print(f"找不到输入文件：{source}")
        return 2
    args.frames_dir.mkdir(parents=True, exist_ok=True)
    for old in args.frames_dir.glob("frame-*.png"):
        old.unlink()

    # 用真实窗口（windows 平台插件）而不是 offscreen：后者没有中文字体。
    os.environ.setdefault("QT_QPA_PLATFORM", "windows")
    os.environ.setdefault("PYTHONUTF8", "1")
    # 用隔离的配置/历史/输出目录，避免把本机真实历史记录拍进文档截图。
    isolated_home = ROOT / ".tools" / "gui-progress-home"
    shutil.rmtree(isolated_home, ignore_errors=True)
    isolated_home.mkdir(parents=True)
    # 模型权重仍复用用户目录里已经下载好的那份，避免取证时重新下载数 GB。
    real_models = Path(os.environ.get("APPDATA", "")) / "asr-transcriber" / "models"
    if real_models.exists():
        os.environ["ASR_TRANSCRIBER_MODEL_DIR"] = str(real_models)
    os.environ["ASR_TRANSCRIBER_HOME"] = str(isolated_home)
    os.environ["ASR_TRANSCRIBER_OUTPUT_DIR"] = str(ROOT / "示例输出")

    from PySide6.QtCore import QTimer

    from asr_transcriber.app import create_app
    from asr_transcriber.core import env as env_module
    from asr_transcriber.core.config import AppConfig
    from asr_transcriber.core.logging_setup import setup_logging
    from asr_transcriber.gui.main_window import MainWindow

    config = AppConfig()
    config.first_run_done = True
    config.theme = "dark"
    env_module.configure_hf_environment(
        model_dir=config.resolved_model_dir(), endpoint=config.hf_endpoint
    )
    setup_logging(level=config.log_level_num())
    app, _ = create_app([])
    window = MainWindow(config)
    window.resize(1280, 820)
    window.show()

    started = time.monotonic()
    print(f"加入队列：{source.name}")
    window._enqueue_paths([str(source)])
    app.processEvents()

    task_id = None
    if window._tasks:
        task_id = next(reversed(window._tasks))

    frames: list[dict[str, object]] = []
    state = {"index": 0, "done_at": None, "finished": False}

    def capture() -> None:
        index = state["index"]
        record = window._tasks.get(task_id) if task_id else None
        path = args.frames_dir / f"frame-{index:02d}.png"
        ok = window.grab().save(str(path), "PNG")
        frames.append(
            {
                "index": index,
                "elapsed": round(time.monotonic() - started, 2),
                "status": record.status.value if record else "unknown",
                "percent": round(record.progress * 100, 2) if record else 0.0,
                "processed_seconds": round(record.processed_seconds, 2) if record else 0.0,
                "duration_seconds": round(record.duration, 2) if record else 0.0,
                "message": getattr(record, "message", "") if record else "",
                "saved": bool(ok),
            }
        )
        state["index"] = index + 1
        elapsed = time.monotonic() - started
        print(
            f"[{elapsed:6.1f}s] frame-{index:02d} status={frames[-1]['status']} "
            f"percent={frames[-1]['percent']} processed={frames[-1]['processed_seconds']}s"
        )
        if record is not None and record.status.value in ("completed", "failed", "cancelled"):
            if state["done_at"] is None:
                state["done_at"] = time.monotonic()
            elif time.monotonic() - state["done_at"] > args.interval * 1.5:
                timer.stop()
                state["finished"] = True
                app.quit()
                return
        if elapsed > args.max_seconds:
            timer.stop()
            app.quit()

    timer = QTimer()
    timer.setInterval(int(args.interval * 1000))
    timer.timeout.connect(capture)
    timer.start()

    app.exec()

    report = {
        "input": str(source),
        "interval": args.interval,
        "frames": frames,
        "passed": state["finished"],
        "source_duration": frames[-1]["duration_seconds"] if frames else 0.0,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"记录了 {len(frames)} 帧，报告：{args.report}")
    return 0 if state["finished"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
