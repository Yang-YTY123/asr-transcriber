"""引擎注册表：内置型号 + 用户配置扩展（新增同家族型号 = 改配置，零代码）。"""

from __future__ import annotations

import json
import logging
from typing import Any

from asr_transcriber.core.config import engines_override_path
from asr_transcriber.engines.base import AsrEngine, EngineContext, EngineSpec

log = logging.getLogger(__name__)

#: 适配器名 → 类。只按"家族"注册，不按型号注册。
_ADAPTERS: dict[str, type[AsrEngine]] = {}
_SPECS: dict[str, EngineSpec] = {}
_OVERRIDES_LOADED = False
_INVALID_OVERRIDES: list[tuple[str, str, str]] = []

BUILTIN_SPECS: tuple[EngineSpec, ...] = (
    EngineSpec(
        engine_id="qwen3-asr-1.7b",
        display_name="Qwen3-ASR-1.7B（推荐）",
        family="qwen3",
        adapter="qwen3",
        model_id="Qwen/Qwen3-ASR-1.7B",
        extra="qwen",
        description="准确率优先，中英混说与方言表现最好；时间轴由对齐角色补全。",
    ),
    EngineSpec(
        engine_id="qwen3-asr-0.6b",
        display_name="Qwen3-ASR-0.6B（轻量）",
        family="qwen3",
        adapter="qwen3",
        model_id="Qwen/Qwen3-ASR-0.6B",
        extra="qwen",
        description="显存/速度友好，精度略低于 1.7B。",
    ),
    EngineSpec(
        engine_id="faster-whisper-large-v3-turbo",
        display_name="faster-whisper large-v3-turbo",
        family="whisper",
        adapter="whisper",
        model_id="deepdml/faster-whisper-large-v3-turbo-ct2",
        extra="whisper",
        description="原生时间戳、支持小语种，适合需要 SRT 或多语言时使用。",
    ),
    EngineSpec(
        engine_id="faster-whisper-large-v3",
        display_name="faster-whisper large-v3（更准更慢）",
        family="whisper",
        adapter="whisper",
        model_id="Systran/faster-whisper-large-v3",
        extra="whisper",
        description="Whisper 最大模型，速度较慢。",
    ),
)


def register_adapter(name: str, adapter_cls: type[AsrEngine]) -> None:
    """注册一个引擎家族适配器（插件/测试用）。"""
    _ADAPTERS[name] = adapter_cls
    log.debug("已注册引擎适配器：%s -> %s", name, adapter_cls.__name__)


def register_spec(spec: EngineSpec) -> None:
    """注册一个可选的引擎型号。"""
    if spec.adapter not in _ADAPTERS:
        raise KeyError(f"未知的引擎适配器：{spec.adapter}")
    _SPECS[spec.engine_id] = spec


def _ensure_loaded() -> None:
    global _OVERRIDES_LOADED
    if _OVERRIDES_LOADED:
        return
    _OVERRIDES_LOADED = True
    register_builtin_adapters()
    for spec in BUILTIN_SPECS:
        _SPECS.setdefault(spec.engine_id, spec)
    _load_overrides()


def register_builtin_adapters() -> None:
    """延迟导入内置适配器，避免 GUI 启动就 import torch。"""
    if "qwen3" in _ADAPTERS:
        return
    from asr_transcriber.engines.faster_whisper import FasterWhisperEngine
    from asr_transcriber.engines.qwen3 import Qwen3Engine

    register_adapter("qwen3", Qwen3Engine)
    register_adapter("whisper", FasterWhisperEngine)


def _load_overrides() -> None:
    """读取 ``engines.local.json``：不写一行代码即可新增同家族型号。"""
    path = engines_override_path()
    if not path.exists():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("引擎扩展配置解析失败：%s", exc)
        return

    for item in payload.get("engines", []):
        if not isinstance(item, dict):
            continue
        engine_id = str(item.get("engine_id") or "")
        display_name = str(item.get("display_name") or engine_id)
        try:
            spec = EngineSpec(
                engine_id=str(item["engine_id"]),
                display_name=display_name,
                family=str(item.get("family") or item.get("adapter", "")),
                adapter=str(item["adapter"]),
                model_id=str(item["model_id"]),
                extra=str(item.get("extra") or "qwen"),
                description=str(item.get("description") or "用户自定义引擎"),
                options=dict(item.get("options") or {}),
            )
            register_spec(spec)
            log.info("已加载自定义引擎：%s（%s）", spec.engine_id, spec.model_id)
        except (KeyError, TypeError) as exc:
            reason = f"缺少有效配置：{exc}" if not isinstance(exc, KeyError) else "该模型架构需要扩展适配器"
            _INVALID_OVERRIDES.append((engine_id, display_name, reason))
            log.warning("跳过无效的自定义引擎配置 %s：%s", item, exc)


def invalid_overrides() -> list[tuple[str, str, str]]:
    """返回无法加载的自定义引擎（engine_id、显示名、原因），供 GUI 标出。

    这些条目不会从下拉框里静默消失，而是以禁用项展示，提醒用户配置有误。
    """
    _ensure_loaded()
    return list(_INVALID_OVERRIDES)


def reload_overrides() -> None:
    """重新读取 ``engines.local.json``（添加自定义模型后调用）。"""
    global _OVERRIDES_LOADED
    _INVALID_OVERRIDES.clear()
    _SPECS.clear()
    _OVERRIDES_LOADED = False
    _ensure_loaded()


def list_specs() -> list[EngineSpec]:
    """返回所有可选引擎（内置 + 用户自定义）。"""
    _ensure_loaded()
    return list(_SPECS.values())


def get_spec(engine_id: str) -> EngineSpec:
    _ensure_loaded()
    if engine_id not in _SPECS:
        # 兼容历史配置里已删除的引擎：回退到默认
        fallback = BUILTIN_SPECS[0].engine_id
        log.warning("未知引擎 %s，回退到 %s", engine_id, fallback)
        return _SPECS[fallback]
    return _SPECS[engine_id]


def get_adapter_class(adapter: str) -> type[AsrEngine]:
    _ensure_loaded()
    if adapter not in _ADAPTERS:
        raise KeyError(f"未知的引擎适配器：{adapter}")
    return _ADAPTERS[adapter]


def create_engine(engine_id: str, context: EngineContext) -> AsrEngine:
    """按配置创建引擎实例（不加载权重）。"""
    spec = get_spec(engine_id)
    adapter_cls = get_adapter_class(spec.adapter)
    return adapter_cls(spec, context)


def engine_available(engine_id: str) -> bool:
    """依赖是否齐全；缺失时由 GUI 提供"一键补装"。"""
    try:
        spec = get_spec(engine_id)
        adapter_cls = get_adapter_class(spec.adapter)
    except KeyError:
        return False
    return adapter_cls.dependencies_ready()


def missing_dependencies(engine_id: str) -> list[str]:
    spec = get_spec(engine_id)
    adapter_cls = get_adapter_class(spec.adapter)
    return adapter_cls.missing_modules()


def reset_for_tests() -> None:
    """测试辅助：清空注册表（保留内置适配器）。"""
    global _OVERRIDES_LOADED
    _SPECS.clear()
    _OVERRIDES_LOADED = False


def engine_options(engine_id: str) -> dict[str, Any]:
    return dict(get_spec(engine_id).options)
