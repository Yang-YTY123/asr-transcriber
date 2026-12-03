"""用户配置：单文件 JSON，原子写入，字段向后兼容。"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from asr_transcriber.core import paths
from asr_transcriber.core.env import DEFAULT_HF_ENDPOINT

log = logging.getLogger(__name__)

LANGUAGE_MODES = ("auto", "zh", "en", "ja")
THEMES = ("dark", "light")
DEVICE_CHOICES = ("auto", "cuda", "cpu")


@dataclass
class AppConfig:
    """应用配置。

    所有目录字段都保存为字符串且允许为空；为空时由 :mod:`paths` 在运行时推导，
    因此配置文件可以跨机器复制而不会带出别人的绝对路径。
    """

    engine_id: str = "qwen3-asr-1.7b"
    aligner_id: str = "auto"
    output_dir: str = ""
    model_dir: str = ""
    language_mode: str = "auto"
    #: 界面语言（zh/en）；空串表示尚未判定，首次启动时按系统语言写入
    ui_language: str = ""
    srt_enabled: bool = True
    device: str = "auto"
    hf_endpoint: str = DEFAULT_HF_ENDPOINT
    theme: str = "dark"
    history_visible: bool = True
    first_run_done: bool = False
    max_segment_chars: int = 42
    log_level: str = "INFO"
    window_width: int = 1180
    window_height: int = 780
    notification_enabled: bool = True
    max_history: int = 500

    # ---- 路径解析 --------------------------------------------------------
    def resolved_output_dir(self) -> Path:
        if self.output_dir:
            return Path(self.output_dir).expanduser()
        return paths.default_output_dir()

    def resolved_model_dir(self) -> Path:
        if self.model_dir:
            return Path(self.model_dir).expanduser()
        return paths.default_model_dir()

    # ---- 持久化 ----------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None) -> AppConfig:
        target = path or paths.config_path()
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("配置文件读取失败，使用默认配置：%s", exc)
            return cls()

        known = {f.name for f in fields(cls)}
        data = {k: v for k, v in raw.items() if k in known}
        config = cls(**data)
        config.sanitize()
        return config

    def sanitize(self) -> None:
        """修正非法值，避免坏配置让 GUI 崩溃。"""
        if self.language_mode not in LANGUAGE_MODES:
            self.language_mode = "auto"
        if self.ui_language not in ("", "zh", "en"):
            self.ui_language = ""
        if self.theme not in THEMES:
            self.theme = "dark"
        if self.device not in DEVICE_CHOICES:
            self.device = "auto"
        if not isinstance(self.max_segment_chars, int) or not 10 <= self.max_segment_chars <= 200:
            self.max_segment_chars = 42
        if not isinstance(self.max_history, int) or not 10 <= self.max_history <= 5000:
            self.max_history = 500
        if not self.output_dir:
            self.output_dir = ""
        if not (0.5 <= (self.log_level_num() / 10) <= 50):  # 防呆，实际无副作用
            self.log_level = "INFO"

    def log_level_num(self) -> int:
        return {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}.get(self.log_level, 20)

    def save(self, path: Path | None = None) -> None:
        target = path or paths.config_path()
        paths.ensure_dir(target.parent)
        payload = asdict(self)
        _atomic_write_json(target, payload)

    def copy(self) -> AppConfig:
        return AppConfig(**asdict(self))


def _atomic_write_json(target: Path, payload: Any) -> None:
    """先写临时文件再替换，避免中断导致配置/历史损坏。"""
    paths.ensure_dir(target.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def engines_override_path() -> Path:
    """用户自定义引擎变体的配置文件（零代码新增同家族型号）。"""
    return paths.app_home() / "engines.local.json"
