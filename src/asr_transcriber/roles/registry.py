"""角色注册表：``role -> {role_id: RoleSpec}``，按角色而非型号组织。"""

from __future__ import annotations

import logging

from asr_transcriber.core.i18n import tr
from asr_transcriber.engines.base import module_available
from asr_transcriber.roles.base import RoleContext, RoleSpec

log = logging.getLogger(__name__)

ALIGNER = "aligner"

ROLE_DESCRIPTIONS: dict[str, str] = {
    ALIGNER: tr("时间轴对齐：给没有原生时间戳的引擎补词/字级时间轴，用于 SRT 导出"),
    "diarizer": tr("说话人分离：为未来模型预留，管道只依赖角色接口"),
    "punctuator": tr("标点与格式化：为未来模型预留"),
}

_ROLES: dict[str, dict[str, RoleSpec]] = {}
_BUILTINS_LOADED = False


def _ensure_builtin_roles() -> None:
    """延迟注册内置角色实现，避免在 GUI 启动时 import torch。"""
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    _BUILTINS_LOADED = True
    import asr_transcriber.aligners  # noqa: F401  (import 副作用完成注册)


def register_role(spec: RoleSpec) -> None:
    """注册角色实现（插件作者与内置实现共用）。"""
    role_map = _ROLES.setdefault(spec.role, {})
    role_map[spec.role_id] = spec
    log.debug("已注册角色实现：%s/%s", spec.role, spec.role_id)


def list_specs(role: str | None = None) -> list[RoleSpec]:
    _ensure_builtin_roles()
    if role is None:
        return [spec for mapping in _ROLES.values() for spec in mapping.values()]
    return list(_ROLES.get(role, {}).values())


def get_spec(role: str, role_id: str) -> RoleSpec:
    _ensure_builtin_roles()
    try:
        return _ROLES[role][role_id]
    except KeyError as exc:
        raise KeyError(tr("未注册的角色实现：{role}/{role_id}", role=role, role_id=role_id)) from exc


def role_available(role: str, role_id: str) -> bool:
    try:
        spec = get_spec(role, role_id)
    except KeyError:
        return False
    return all(module_available(name) for name in spec.required_modules)


def missing_modules(role: str, role_id: str) -> list[str]:
    spec = get_spec(role, role_id)
    return [name for name in spec.required_modules if not module_available(name)]


def create_role(role: str, role_id: str, context: RoleContext) -> object:
    spec = get_spec(role, role_id)
    options = dict(context.options)
    if spec.model_id:
        options.setdefault("model_id", spec.model_id)
    if options != context.options:
        context = RoleContext(device=context.device, model_dir=context.model_dir, options=options)
    return spec.factory(context)


def resolve_aligner(aligner_id: str | None, context: RoleContext) -> object | None:
    """按配置解析对齐器；``auto`` 时选第一个依赖齐全的实现。"""
    _ensure_builtin_roles()
    specs = list_specs(ALIGNER)
    if not specs:
        return None
    if aligner_id and aligner_id not in ("auto", "none"):
        if not role_available(ALIGNER, aligner_id):
            log.warning("对齐器 %s 依赖不齐，自动改用可用的实现", aligner_id)
        else:
            return create_role(ALIGNER, aligner_id, context)
    for spec in specs:
        if role_available(ALIGNER, spec.role_id):
            return create_role(ALIGNER, spec.role_id, context)
    log.info("没有可用的对齐器（缺依赖），SRT 将使用估算时间轴")
    return None


def reset_for_tests() -> None:
    global _BUILTINS_LOADED
    _ROLES.clear()
    _BUILTINS_LOADED = False
