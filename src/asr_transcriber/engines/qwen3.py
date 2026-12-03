"""Qwen3-ASR 家族适配器。

一个适配器覆盖整个家族：0.6B / 1.7B / 未来新型号都只是 ``EngineSpec.model_id``
不同，不需要改这里一行代码。本适配器不做时间轴——那是"对齐角色"的职责。
"""

from __future__ import annotations

import logging

from asr_transcriber.core.errors import DependencyMissingError, EngineLoadError
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.models import AudioClip, EngineCapabilities, Segment, TranscriptResult
from asr_transcriber.engines.base import AsrEngine, EngineProgressFn
from asr_transcriber.services import model_store

log = logging.getLogger(__name__)

# Qwen3-ASR 支持的语言（规范化代码），覆盖中文/英文/日语与主要小语种
_QWEN_LANGUAGES: tuple[str, ...] = (
    "zh",
    "en",
    "yue",
    "ja",
    "ko",
    "fr",
    "de",
    "es",
    "pt",
    "it",
    "ru",
    "ar",
    "id",
    "th",
    "vi",
    "tr",
    "hi",
    "ms",
    "nl",
    "sv",
    "da",
    "fi",
    "pl",
    "cs",
    "fil",
    "fa",
    "el",
    "hu",
    "mk",
    "ro",
)

_LANGUAGE_TO_QWEN: dict[str, str] = {
    "zh": "Chinese",
    "en": "English",
    "ja": "Japanese",
    "yue": "Cantonese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ru": "Russian",
    "ar": "Arabic",
}

_QWEN_TO_LANGUAGE: dict[str, str] = {v.lower(): k for k, v in _LANGUAGE_TO_QWEN.items()}

#: 单次送入模型的音频上限（秒）。GPU 上给足上下文，CPU 上收紧以控制内存与等待时间。
_MAX_SECONDS_GPU = 240.0
_MAX_SECONDS_CPU = 90.0

#: 优先切片长度（秒）。Qwen3-ASR 的 Transformers 后端没有流式回调，一次推理期间
#: 拿不到中间进度；把长音频提前切成小块，才能让"已处理时长"按块真实推进。
_CHUNK_SECONDS_GPU = 30.0
_CHUNK_SECONDS_CPU = 15.0


class Qwen3Engine(AsrEngine):
    """Qwen3-ASR 家族（Transformers 后端）。"""

    family = "qwen3"
    extra = "qwen"
    required_modules = ("qwen_asr", "torch")

    def __init__(self, spec, context) -> None:  # type: ignore[no-untyped-def]
        super().__init__(spec, context)
        self._model = None
        self._load_failed: str | None = None

    # ---- 能力 ------------------------------------------------------------
    def capabilities(self) -> EngineCapabilities:
        gpu = self.context.device.is_gpu
        max_seconds = _MAX_SECONDS_GPU if gpu else _MAX_SECONDS_CPU
        return EngineCapabilities(
            engine_id=self.spec.engine_id,
            display_name=self.spec.display_name,
            family=self.family,
            # 本适配器刻意不启用包内对齐器：时间轴统一走"对齐角色"
            native_timestamps=False,
            supported_languages=_QWEN_LANGUAGES,
            max_audio_seconds=max_seconds,
            preferred_chunk_seconds=_CHUNK_SECONDS_GPU if gpu else _CHUNK_SECONDS_CPU,
            supports_word_timestamps=False,
            is_gpu_accelerated=gpu,
            notes=tr("无原生时间戳，需要 SRT 时自动启用对齐角色打轴。"),
        )

    # ---- 生命周期 --------------------------------------------------------
    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        missing = self.missing_modules()
        if missing:
            raise DependencyMissingError(self.spec.engine_id, self.extra, missing)

        import torch

        dtype_name, quantization = self._precision(torch)
        model_path = self._resolve_model_path()

        from qwen_asr import Qwen3ASRModel

        gpu = self.context.device.is_gpu
        kwargs: dict[str, object] = {
            "dtype": torch.float16 if gpu else torch.float32,
            "device_map": "cuda:0" if gpu else "cpu",
            "max_inference_batch_size": 8 if gpu else 1,
            "max_new_tokens": 2048,
        }
        if quantization is not None:
            kwargs["quantization_config"] = quantization
        if self.spec.options:
            kwargs.update(self.spec.options)

        log.info(
            tr("加载 Qwen3-ASR：%s（device=%s, dtype=%s）"),
            self.spec.model_id,
            self.context.device.label,
            dtype_name,
        )
        try:
            self._model = Qwen3ASRModel.from_pretrained(str(model_path), **kwargs)
        except Exception as exc:
            # int8 CPU 量化失败时回退 FP32，保证"能用"优先
            if quantization is not None:
                log.warning("int8 量化加载失败（%s），回退 FP32", exc)
                kwargs.pop("quantization_config", None)
                try:
                    self._model = Qwen3ASRModel.from_pretrained(str(model_path), **kwargs)
                    self._load_failed = tr("int8 量化不可用，已回退 FP32：{exc}", exc=exc)
                    return
                except Exception as retry_exc:
                    raise EngineLoadError(tr("Qwen3-ASR 模型加载失败"), detail=str(retry_exc)) from retry_exc
            raise EngineLoadError(tr("Qwen3-ASR 模型加载失败"), detail=str(exc)) from exc

    def _resolve_model_path(self):  # type: ignore[no-untyped-def]
        """从镜像下载/校验权重；首次使用会阻塞一段时间。"""
        try:
            return model_store.ensure_model(
                self.spec.model_id,
                self.context.model_dir,
                progress=self.load_progress,
            )
        except Exception as exc:
            raise EngineLoadError(
                tr("模型权重不可用：{model_id}", model_id=self.spec.model_id),
                detail=str(exc),
            ) from exc

    def _precision(self, torch_module):  # type: ignore[no-untyped-def]
        """返回 (dtype 名称, 量化配置)。

        GPU 一律 FP16；CPU 上若装了 torchao 则尝试 int8 权重量化，
        否则回退 FP32（qwen-asr 未提供 CPU int8 的原生开关）。
        """
        if self.context.device.is_gpu:
            return "float16", None
        try:
            from torchao.quantization import Int8WeightOnlyConfig  # type: ignore

            return "int8", Int8WeightOnlyConfig()
        except Exception:  # pragma: no cover - 取决于可选依赖
            log.info("未安装 torchao，Qwen3-ASR 在 CPU 上使用 FP32（速度较慢）")
            return "float32", None

    def _release(self) -> None:
        self._model = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # pragma: no cover
            pass

    # ---- 推理 ------------------------------------------------------------
    def transcribe(
        self,
        audio: AudioClip,
        lang: str | None = None,
        *,
        want_timestamps: bool = False,
        progress: EngineProgressFn | None = None,
    ) -> TranscriptResult:
        self._ensure_loaded()
        assert self._model is not None

        kwargs: dict[str, object] = {"audio": str(audio.path)}
        qwen_lang = _LANGUAGE_TO_QWEN.get((lang or "").lower() or "")
        if qwen_lang:
            kwargs["language"] = qwen_lang

        if progress:
            progress(0.0, tr("推理中"))
        try:
            raw = self._model.transcribe(**kwargs)
        except Exception as exc:
            raise EngineLoadError(tr("Qwen3-ASR 推理失败"), detail=str(exc)) from exc
        if progress:
            progress(audio.duration, tr("推理完成"))

        first = raw[0] if isinstance(raw, (list, tuple)) and raw else raw
        text = str(getattr(first, "text", "") or "").strip()
        detected = getattr(first, "language", None)
        language = _to_canonical(detected)
        segment = Segment(text=text)
        return TranscriptResult(
            segments=[segment] if text else [],
            language=language,
            engine_id=self.spec.engine_id,
            has_timestamps=False,
            raw={"model": self.spec.model_id, "detected_language": detected},
        )


def _to_canonical(detected: object) -> str | None:
    if not detected:
        return None
    name = str(detected).strip()
    mapped = _QWEN_TO_LANGUAGE.get(name.lower())
    if mapped:
        return mapped
    # 有些版本直接返回 "zh"/"Chinese (Mandarin)" 之类的值
    lowered = name.lower()
    if lowered in _QWEN_LANGUAGES:
        return lowered
    for code, qwen_name in _LANGUAGE_TO_QWEN.items():
        if qwen_name.lower() in lowered:
            return code
    return None

