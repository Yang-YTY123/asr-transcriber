"""运行环境引导：在 import torch / huggingface 之前设置镜像相关环境变量。

HuggingFace 生态在 *import 时* 读取 ``HF_ENDPOINT``/``HF_HOME``，因此必须在
任何 ``transformers``/``huggingface_hub``/``qwen_asr`` 导入之前调用
:func:`configure_hf_environment`。GUI、CLI、管道入口都会先调用它。
"""

from __future__ import annotations

import os
from pathlib import Path

from asr_transcriber.core import paths

_DONE = False
DEFAULT_HF_ENDPOINT = "https://hf-mirror.com"


def configure_hf_environment(
    *,
    model_dir: Path | None = None,
    endpoint: str | None = None,
    force: bool = False,
) -> dict[str, str]:
    """设置 HF 镜像与缓存目录，返回本次生效的关键环境变量。

    已存在的用户环境变量优先（允许高级用户覆盖），除非 ``force=True``。
    """
    global _DONE
    if _DONE and not force and model_dir is None and endpoint is None:
        return _snapshot()

    base = Path(model_dir) if model_dir else paths.default_model_dir()
    hf_home = base / "hf"
    hf_home.mkdir(parents=True, exist_ok=True)

    if force or not os.environ.get("HF_ENDPOINT"):
        os.environ["HF_ENDPOINT"] = endpoint or DEFAULT_HF_ENDPOINT
    if force or not os.environ.get("HF_HOME"):
        os.environ["HF_HOME"] = str(hf_home)
    if force or not os.environ.get("HF_HUB_CACHE"):
        os.environ["HF_HUB_CACHE"] = str(hf_home / "hub")
    if force or not os.environ.get("TRANSFORMERS_CACHE"):
        os.environ["TRANSFORMERS_CACHE"] = str(hf_home / "hub")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # 避免第三方库把交互式进度条写到 GUI 进程的 stderr 里
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "0")

    _DONE = True
    return _snapshot()


def _snapshot() -> dict[str, str]:
    keys = ["HF_ENDPOINT", "HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE"]
    return {k: os.environ.get(k, "") for k in keys}


def hf_endpoint() -> str:
    return os.environ.get("HF_ENDPOINT") or DEFAULT_HF_ENDPOINT


def model_dir() -> Path:
    home = os.environ.get("HF_HOME")
    if home:
        return Path(home).parent
    return paths.default_model_dir()
