"""引擎生命周期管理：按需加载、切换时释放显存、统一注入设备画像。"""

from __future__ import annotations

import logging
from pathlib import Path

from asr_transcriber.core.device import CPU_PROFILE, DeviceProfile, detect_device
from asr_transcriber.core.models import EngineCapabilities
from asr_transcriber.engines.base import AsrEngine, EngineContext, LoadProgressFn
from asr_transcriber.engines.registry import create_engine
from asr_transcriber.roles.base import RoleContext
from asr_transcriber.roles.registry import ALIGNER, resolve_aligner

log = logging.getLogger(__name__)


def capabilities_for(
    engine_id: str,
    *,
    model_dir: Path | None = None,
    device: DeviceProfile | None = None,
    hf_endpoint: str = "",
) -> EngineCapabilities:
    """不加载模型即可获得能力声明（GUI 用它决定控件状态）。"""
    from asr_transcriber.core import paths

    context = EngineContext(
        device=device or CPU_PROFILE,
        model_dir=model_dir or paths.default_model_dir(),
        hf_endpoint=hf_endpoint,
    )
    return create_engine(engine_id, context).capabilities()


class EngineManager:
    """同一时刻只保留一个 ASR 引擎，避免 12GB 显存被多个模型挤爆。"""

    def __init__(
        self,
        *,
        model_dir: Path,
        device: DeviceProfile | None = None,
        hf_endpoint: str = "",
        device_preference: str = "auto",
    ) -> None:
        self.model_dir = model_dir
        self._device = device
        self._device_preference = device_preference
        self.hf_endpoint = hf_endpoint
        self._engine: AsrEngine | None = None
        self._engine_id: str | None = None
        self._aligner: object | None = None
        self._aligner_id: str | None = None

    # ---- 设备 ------------------------------------------------------------
    @property
    def device(self) -> DeviceProfile:
        if self._device is None:
            self._device = detect_device(self._device_preference)
        return self._device

    def refresh_device(self, preference: str = "auto") -> DeviceProfile:
        self._device_preference = preference
        self._device = detect_device(preference)
        return self._device

    # ---- ASR 引擎 --------------------------------------------------------
    def get(self, engine_id: str, load_progress: LoadProgressFn | None = None) -> AsrEngine:
        if self._engine is not None and self._engine_id == engine_id:
            self._engine.set_load_progress(load_progress)
            return self._engine

        self.unload_engine()
        context = EngineContext(
            device=self.device,
            model_dir=self.model_dir,
            hf_endpoint=self.hf_endpoint,
        )
        engine = create_engine(engine_id, context)
        engine.set_load_progress(load_progress)
        self._engine = engine
        self._engine_id = engine_id
        return engine

    def capabilities(self, engine_id: str) -> EngineCapabilities:
        """优先用已加载引擎的真实设备信息。"""
        if self._engine is not None and self._engine_id == engine_id:
            return self._engine.capabilities()
        return capabilities_for(engine_id, model_dir=self.model_dir, device=self.device)

    def unload_engine(self) -> None:
        if self._engine is not None:
            log.info("释放引擎：%s", self._engine_id)
            try:
                self._engine.unload()
            except Exception as exc:  # pragma: no cover
                log.warning("释放引擎失败：%s", exc)
        self._engine = None
        self._engine_id = None

    # ---- 对齐角色 --------------------------------------------------------
    def get_aligner(self, aligner_id: str = "auto", load_progress: LoadProgressFn | None = None) -> object | None:
        if self._aligner is not None and self._aligner_id == aligner_id:
            return self._aligner
        context = RoleContext(
            device=self.device,
            model_dir=self.model_dir,
            options={"load_progress": load_progress} if load_progress else {},
        )
        aligner = resolve_aligner(aligner_id, context)
        if aligner is not None and load_progress is not None and hasattr(aligner, "load_progress"):
            try:
                aligner.load_progress = load_progress  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover
                pass
        self._aligner = aligner
        self._aligner_id = aligner_id
        return aligner

    def unload_aligner(self) -> None:
        if self._aligner is not None and hasattr(self._aligner, "unload"):
            try:
                self._aligner.unload()  # type: ignore[attr-defined]
            except Exception as exc:  # pragma: no cover
                log.warning("释放对齐器失败：%s", exc)
        self._aligner = None
        self._aligner_id = None

    # ---- 汇总 ------------------------------------------------------------
    def shutdown(self) -> None:
        self.unload_engine()
        self.unload_aligner()

    def __enter__(self) -> EngineManager:
        return self

    def __exit__(self, *exc: object) -> None:
        self.shutdown()


def aligned_role_ids() -> list[str]:
    """可用对齐器列表（自检与设置页使用）。"""
    from asr_transcriber.roles.registry import list_specs

    return [spec.role_id for spec in list_specs(ALIGNER)]
