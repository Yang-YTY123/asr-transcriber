"""设备探测：有 GPU 用 FP16，无 GPU 自动使用 int8/CPU 并提示会变慢。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from asr_transcriber.core.i18n import tr

log = logging.getLogger(__name__)

DeviceKind = Literal["cuda", "cpu"]


@dataclass(frozen=True)
class DeviceProfile:
    """运行设备画像，由引擎适配器翻译成各自框架的参数。"""

    kind: DeviceKind
    name: str
    vram_gb: float = 0.0
    torch_available: bool = False
    precision: str = "fp32"  # fp16 / int8 / fp32

    @property
    def is_gpu(self) -> bool:
        return self.kind == "cuda"

    @property
    def label(self) -> str:
        if self.is_gpu:
            return f"{self.name} · FP16"
        return f"CPU · {'INT8' if self.precision == 'int8' else 'FP32'}"

    @property
    def slow_warning(self) -> str:
        return tr("未检测到可用 CUDA GPU，已回退到 CPU 推理，速度会明显变慢。") if not self.is_gpu else ""

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "name": self.name,
            "vram_gb": round(self.vram_gb, 1),
            "precision": self.precision,
            "label": self.label,
        }


CPU_PROFILE = DeviceProfile(kind="cpu", name="CPU", precision="int8")


def detect_device(preference: str = "auto") -> DeviceProfile:
    """探测推理设备。

    Args:
        preference: ``auto`` / ``cuda`` / ``cpu``。``cuda`` 不可用时仍回退 CPU，
            但会在返回值里如实反映，调用方负责提示用户。
    """
    if preference == "cpu":
        return _cpu_profile(tr("用户强制使用 CPU"))
    try:
        import torch  # 延迟导入：GUI 启动时不应加载 2GB 的 torch
    except Exception as exc:  # pragma: no cover - 取决于安装状态
        log.info("未安装 torch（%s），使用 CPU 配置", exc)
        return DeviceProfile(kind="cpu", name="CPU", precision="fp32", torch_available=False)

    try:
        if preference in ("auto", "cuda") and torch.cuda.is_available():
            index = torch.cuda.current_device()
            props = torch.cuda.get_device_properties(index)
            vram = props.total_memory / (1024**3)
            name = torch.cuda.get_device_name(index)
            log.info("检测到 GPU：%s（%.1f GB，sm_%d%d）", name, vram, props.major, props.minor)
            return DeviceProfile(
                kind="cuda",
                name=name,
                vram_gb=vram,
                torch_available=True,
                precision="fp16",
            )
    except Exception as exc:  # pragma: no cover
        log.warning("CUDA 探测失败：%s", exc)

    return _cpu_profile(tr("CUDA 不可用"))


def _cpu_profile(reason: str) -> DeviceProfile:
    log.info("使用 CPU 推理（%s）", reason)
    return DeviceProfile(
        kind="cpu",
        name=f"CPU（{reason}）",
        precision="int8",
        torch_available=_torch_installed(),
    )


def _torch_installed() -> bool:
    import importlib.util

    return importlib.util.find_spec("torch") is not None


def cuda_diagnostics() -> dict[str, object]:
    """自检向导用：返回 CUDA/torch 的详细状态。"""
    info: dict[str, object] = {
        "torch_installed": False,
        "torch_version": None,
        "cuda_built": None,
        "cuda_available": False,
        "device_name": None,
        "vram_gb": None,
        "error": None,
    }
    try:
        import torch
    except Exception as exc:
        info["error"] = str(exc)
        return info

    info["torch_installed"] = True
    info["torch_version"] = torch.__version__
    info["cuda_built"] = torch.version.cuda
    try:
        info["cuda_available"] = bool(torch.cuda.is_available())
    except Exception as exc:  # pragma: no cover
        info["error"] = str(exc)
        return info
    if info["cuda_available"]:
        try:
            props = torch.cuda.get_device_properties(0)
            info["device_name"] = torch.cuda.get_device_name(0)
            info["vram_gb"] = round(props.total_memory / (1024**3), 1)
        except Exception as exc:  # pragma: no cover
            info["error"] = str(exc)
    return info
