"""辅助模型“角色”抽象。

ASR 引擎之外的能力（对齐、说话人分离、标点恢复……）都以"角色"注册，
框架本体不认识任何具体模型，新增角色实现无需修改管道。
"""

from __future__ import annotations

from asr_transcriber.core.models import AudioClip, Word
from asr_transcriber.roles.base import (
    AlignerCapabilities,
    AlignerProtocol,
    RoleContext,
    RoleSpec,
)
from asr_transcriber.roles.registry import (
    ALIGNER,
    ROLE_DESCRIPTIONS,
    create_role,
    list_specs,
    register_role,
    resolve_aligner,
)

__all__ = [
    "ALIGNER",
    "ROLE_DESCRIPTIONS",
    "AlignerCapabilities",
    "AlignerProtocol",
    "AudioClip",
    "RoleContext",
    "RoleSpec",
    "Word",
    "create_role",
    "list_specs",
    "register_role",
    "resolve_aligner",
]
