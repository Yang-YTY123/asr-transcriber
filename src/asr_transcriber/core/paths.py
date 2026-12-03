"""应用路径推导：所有目录都来自环境变量或用户配置，绝不硬编码盘符。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from asr_transcriber import APP_NAME

#: 允许用环境变量整体迁移用户数据目录（测试/便携模式使用）。
HOME_ENV = "ASR_TRANSCRIBER_HOME"
MODEL_DIR_ENV = "ASR_TRANSCRIBER_MODEL_DIR"
OUTPUT_DIR_ENV = "ASR_TRANSCRIBER_OUTPUT_DIR"


def _documents_dir() -> Path:
    """返回用户的"文档"目录；OneDrive 重定向等情况下一层层回退。"""
    profile = Path(os.environ.get("USERPROFILE") or Path.home())
    candidates = [
        profile / "Documents",
        profile / "OneDrive" / "Documents",
        profile / "OneDrive" / "文档",
        profile / "文档",
    ]
    for cand in candidates:
        if cand.is_dir():
            return cand
    return profile


def app_home() -> Path:
    """用户数据根目录，默认 ``%APPDATA%\\asr-transcriber``。"""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override).expanduser().resolve()
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_NAME
    return Path.home() / f".{APP_NAME}"


def project_root() -> Path:
    """源码/便携目录（包含 ``pyproject.toml`` 与 ``.tools`` 的那一层）。

    从 ``src/asr_transcriber/core/paths.py`` 上溯四级；打包成 wheel 安装时也
    能定位到安装目录，不会把路径写死。
    """
    return Path(__file__).resolve().parents[3]


def portable_ffmpeg_dir() -> Path:
    """bootstrap 下载的便携 ffmpeg 所在目录（``.tools/ffmpeg/bin``）。"""
    return project_root() / ".tools" / "ffmpeg" / "bin"


def tools_dir() -> Path:
    """项目内工具目录（uv、wheel 缓存、便携 ffmpeg、日志）。"""
    override = os.environ.get("ASR_TRANSCRIBER_TOOLS_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return project_root() / ".tools"



def config_path() -> Path:
    return app_home() / "config.json"


def history_path() -> Path:
    return app_home() / "history.json"


def log_dir() -> Path:
    return app_home() / "logs"


def temp_dir() -> Path:
    """任务临时目录（抽轨 wav、VAD 切片），启动时清理。"""
    return app_home() / "temp"


def default_model_dir() -> Path:
    """模型权重默认缓存目录，可用环境变量覆盖。"""
    override = os.environ.get(MODEL_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()
    return app_home() / "models"


def default_output_dir() -> Path:
    """默认输出目录：用户的"文档"下建一个可见的目录。"""
    override = os.environ.get(OUTPUT_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()
    from asr_transcriber.core.i18n import tr

    return _documents_dir() / tr("ASR 转录结果")


def ensure_dir(path: Path) -> Path:
    """创建目录并返回它。"""
    path.mkdir(parents=True, exist_ok=True)
    return path


def make_temp_dir(prefix: str = "task-") -> Path:
    """为单个任务创建隔离的临时目录。"""
    base = ensure_dir(temp_dir())
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))


def is_subpath(child: Path, parent: Path) -> bool:
    """判断 child 是否位于 parent 之下（不抛异常）。"""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def human_duration(seconds: float | None) -> str:
    """把秒数格式化为 ``mm:ss`` / ``h:mm:ss``。"""
    if seconds is None:
        return "--:--"
    seconds = max(0.0, float(seconds))
    total = round(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def human_seconds(seconds: float | None) -> str:
    """把秒数格式化为带单位的可读文本（用于耗时汇总），随界面语言翻译。"""
    from asr_transcriber.core.i18n import tr

    if seconds is None:
        return "--"
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f} {tr('秒')}"
    total = round(seconds)
    m, s = divmod(total, 60)
    if m < 60:
        return f"{m} {tr('分')} {s} {tr('秒')}"
    h, m = divmod(m, 60)
    return f"{h} {tr('小时')} {m} {tr('分')}"
