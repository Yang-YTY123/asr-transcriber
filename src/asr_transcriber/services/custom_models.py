"""用户自定义模型：把 Hugging Face 仓库或本地目录注册成引擎型号。

设计原则（见 docs/ARCHITECTURE.md）：
- 适配器按“家族”注册，自定义型号只产生一条 EngineSpec（写入 engines.local.json），
  不复制任何推理代码；
- 能自动判断的（仓库是否存在、目录结构是否像模型）在添加时校验；
- 无法自动补依赖的（全新架构）给出明确错误，而不是静默失败。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from asr_transcriber.core.config import engines_override_path
from asr_transcriber.core.i18n import tr

log = logging.getLogger(__name__)

_WEIGHT_SUFFIXES = (".safetensors", ".bin", ".gguf", ".onnx", ".pt", ".pth")
_LOCAL_REQUIRED = ("config.json",)


class CustomModelError(ValueError):
    """自定义模型校验失败，message 可直接展示给用户。"""


@dataclass(frozen=True)
class CustomModelInfo:
    """添加成功后的摘要，供 GUI 提示。"""

    engine_id: str
    display_name: str
    model_id: str
    files: tuple[str, ...] = ()


def _slug(text: str, fallback: str = "model") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", text).strip("-._").lower()
    return cleaned[:48] or fallback


def _default_name(source: str, is_local: bool) -> str:
    if is_local:
        return Path(source).name or "custom-model"
    return source.rstrip("/").split("/")[-1] or "custom-model"


def _weight_files(files: list[str]) -> list[str]:
    return [name for name in files if name.lower().endswith(_WEIGHT_SUFFIXES)]


def _list_local_files(directory: Path) -> list[str]:
    return [str(path.relative_to(directory)) for path in directory.rglob("*") if path.is_file()]


def _validate_local(directory: Path) -> tuple[str, ...]:
    if not directory.exists():
        raise CustomModelError(tr("本地目录不存在：{path}", path=directory))
    if not directory.is_dir():
        raise CustomModelError(tr("所选路径不是目录：{path}", path=directory))
    files = _list_local_files(directory)
    missing = [name for name in _LOCAL_REQUIRED if not (directory / name).exists()]
    if missing:
        raise CustomModelError(
            tr(
                "目录不像一个可加载的模型：缺少 {files}。\n"
                "请选择包含 config.json 与权重的模型目录（Hugging Face 下载目录即可）。",
                files=", ".join(missing),
            )
        )
    if not _weight_files(files):
        raise CustomModelError(tr("目录里没有找到模型权重（.safetensors/.bin/.gguf 等）。"))
    return tuple(files)


def _validate_hf(repo_id: str) -> tuple[str, ...]:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo_id):
        raise CustomModelError(tr("仓库 ID 格式应为 组织名/模型名，例如 Qwen/Qwen3-ASR-0.6B。"))
    try:
        from huggingface_hub import HfApi

        from asr_transcriber.core.env import hf_endpoint

        info = HfApi(endpoint=hf_endpoint()).model_info(repo_id, timeout=15)
    except Exception as exc:
        raise CustomModelError(
            tr("无法访问仓库 {repo}：{error}\n请检查网络、仓库名或访问权限。", repo=repo_id, error=exc)
        ) from exc
    files = [sibling.rfilename for sibling in (info.siblings or [])]
    if not files:
        raise CustomModelError(tr("仓库 {repo} 是空的，或没有可下载文件。", repo=repo_id))
    if "config.json" not in files:
        raise CustomModelError(
            tr("仓库缺少 config.json，可能不是受支持的模型仓库（例如只放了权重）。")
        )
    if not _weight_files(files):
        raise CustomModelError(tr("仓库里没有找到模型权重文件。"))
    return tuple(files)


def _read_payload(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"engines": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CustomModelError(tr("现有引擎配置无法解析：{error}", error=exc)) from exc
    if not isinstance(payload.get("engines"), list):
        payload["engines"] = []
    return payload


def _write_payload(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def add_custom_model(
    *,
    base_engine_id: str,
    source: str,
    is_local: bool,
    display_name: str = "",
) -> CustomModelInfo:
    """校验并保存自定义模型，返回摘要；失败抛 :class:`CustomModelError`。

    这里只做“配置层”的工作：真正的推理仍由 base_engine_id 所属家族的适配器完成。
    因此新架构（没有适配器的家族）会被明确拒绝，而不是注册一个跑不起来的条目。
    """
    from asr_transcriber.engines import registry

    base_spec = registry.get_spec(base_engine_id)

    raw_source = source.strip()
    if not raw_source:
        raise CustomModelError(tr("请填写模型仓库 ID 或选择本地目录。"))

    if is_local:
        directory = Path(raw_source).expanduser().resolve()
        files = _validate_local(directory)
        model_id = str(directory)
    else:
        files = _validate_hf(raw_source)
        model_id = raw_source

    name = display_name.strip() or _default_name(raw_source, is_local)
    engine_id = f"custom-{base_spec.adapter}-{_slug(name)}-{abs(hash(model_id)) % 10000:04d}"
    overrides = _read_payload(engines_override_path())
    entries = [item for item in overrides["engines"] if isinstance(item, dict)]
    if any(str(item.get("engine_id")) == engine_id for item in entries):
        raise CustomModelError(tr("同名自定义模型已存在，请换一个显示名称。"))

    entry = {
        "engine_id": engine_id,
        "display_name": name,
        "family": base_spec.family,
        "adapter": base_spec.adapter,
        "model_id": model_id,
        "extra": base_spec.extra,
        "description": tr("用户自定义模型（{family}）", family=base_spec.localized_name),
        "options": {},
    }
    entries.append(entry)
    overrides["engines"] = entries
    _write_payload(engines_override_path(), overrides)
    registry.reload_overrides()
    log.info("已添加自定义模型：%s -> %s", engine_id, model_id)
    return CustomModelInfo(
        engine_id=engine_id,
        display_name=name,
        model_id=model_id,
        files=files,
    )


def remove_custom_model(engine_id: str) -> bool:
    """从 engines.local.json 删除一个自定义模型（内置型号不会被删除）。"""
    path = engines_override_path()
    if not path.exists():
        return False
    payload = _read_payload(path)
    entries = [item for item in payload["engines"] if isinstance(item, dict)]
    remaining = [item for item in entries if str(item.get("engine_id")) != engine_id]
    if len(remaining) == len(entries):
        return False
    payload["engines"] = remaining
    _write_payload(path, payload)
    from asr_transcriber.engines import registry

    registry.reload_overrides()
    return True
