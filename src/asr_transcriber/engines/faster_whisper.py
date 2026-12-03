"""faster-whisper 家族适配器（large-v3-turbo / large-v3 / 未来同族型号）。

Whisper 原生输出段落级时间戳，因此 ``native_timestamps=True``，
管道会跳过对齐角色直接生成 SRT。
"""

from __future__ import annotations

import logging

from asr_transcriber.core.errors import DependencyMissingError, EngineLoadError
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.models import (
    AudioClip,
    EngineCapabilities,
    Segment,
    TranscriptResult,
    Word,
)
from asr_transcriber.engines.base import AsrEngine, EngineProgressFn
from asr_transcriber.services import model_store

log = logging.getLogger(__name__)

_WHISPER_LANGUAGES: tuple[str, ...] = (
    "zh",
    "en",
    "ja",
    "yue",
    "ko",
    "fr",
    "de",
    "es",
    "pt",
    "it",
    "ru",
    "ar",
    "hi",
    "th",
    "vi",
    "nl",
    "pl",
    "tr",
    "uk",
    "cs",
    "sv",
    "da",
    "fi",
    "no",
    "el",
    "hu",
    "ro",
)


class FasterWhisperEngine(AsrEngine):
    """faster-whisper（CTranslate2）家族适配器。"""

    family = "whisper"
    extra = "whisper"
    required_modules = ("faster_whisper",)

    def __init__(self, spec, context) -> None:  # type: ignore[no-untyped-def]
        super().__init__(spec, context)
        self._model = None
        #: CUDA 初始化失败时的回退说明，会记录到结果元信息里
        self.runtime_note = ""

    # ---- 能力 ------------------------------------------------------------
    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine_id=self.spec.engine_id,
            display_name=self.spec.display_name,
            family=self.family,
            native_timestamps=True,
            supported_languages=_WHISPER_LANGUAGES,
            # Whisper 内部按 30s 窗口滑动，可接受任意长音频
            max_audio_seconds=None,
            supports_word_timestamps=True,
            is_gpu_accelerated=self.context.device.is_gpu,
            notes=tr(tr("原生时间戳；小语种覆盖更广，中文准确率通常低于 Qwen3-ASR。")),
        )

    # ---- 生命周期 --------------------------------------------------------
    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        missing = self.missing_modules()
        if missing:
            raise DependencyMissingError(self.spec.engine_id, self.extra, missing)

        from faster_whisper import WhisperModel

        try:
            model_path = model_store.ensure_model(
                self.spec.model_id,
                self.context.model_dir,
                progress=self.load_progress,
            )
        except Exception as exc:
            # 退而求其次：让 faster-whisper 自己按仓库 id 下载
            log.warning("本地模型不可用（%s），尝试由 faster-whisper 直接下载", exc)
            model_path = None

        model_ref = str(model_path) if model_path else self.spec.model_id
        download_root = str(self.context.model_dir / "faster-whisper")
        use_gpu = self.context.device.is_gpu

        attempts: list[tuple[str, str]] = []
        if use_gpu:
            attempts.append(("cuda", "float16"))
        attempts.append(("cpu", "int8"))
        last_error: Exception | None = None

        for device, compute_type in attempts:
            log.info(
                tr(tr("加载 faster-whisper：%s（device=%s, compute_type=%s）")),
                self.spec.model_id,
                device,
                compute_type,
            )
            try:
                self._model = WhisperModel(
                    model_ref,
                    device=device,
                    compute_type=compute_type,
                    download_root=download_root,
                    cpu_threads=0,
                )
                if use_gpu and device == "cpu":
                    self.runtime_note = tr(tr("GPU 初始化失败（通常是缺少 cuDNN），已自动回退 CPU int8。"))
                    log.warning(self.runtime_note)
                return
            except Exception as exc:  # pragma: no cover - 取决于驱动
                last_error = exc
                log.warning("faster-whisper 以 %s/%s 加载失败：%s", device, compute_type, exc)

        raise EngineLoadError(tr(tr("faster-whisper 模型加载失败")), detail=str(last_error))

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
        want_timestamps: bool = True,
        progress: EngineProgressFn | None = None,
    ) -> TranscriptResult:
        self._ensure_loaded()
        assert self._model is not None

        offset = audio.offset
        try:
            segments_iter, info = self._model.transcribe(
                str(audio.path),
                language=lang if lang and lang != "auto" else None,
                task="transcribe",
                beam_size=5,
                word_timestamps=want_timestamps,
                vad_filter=False,
                condition_on_previous_text=False,
            )
            segments: list[Segment] = []
            for seg in segments_iter:
                words = [
                    Word(w.word, float(w.start) + offset, float(w.end) + offset)
                    for w in (getattr(seg, "words", None) or [])
                    if w.start is not None and w.end is not None
                ]
                segments.append(
                    Segment(
                        text=str(seg.text).strip(),
                        start=float(seg.start) + offset,
                        end=float(seg.end) + offset,
                        words=words,
                    )
                )
                if progress and audio.duration > 0:
                    progress(min(audio.duration, float(seg.end)), tr(tr("转写中")))
        except Exception as exc:
            raise EngineLoadError(tr(tr("faster-whisper 推理失败")), detail=str(exc)) from exc

        if progress:
            progress(audio.duration, tr(tr("转写完成")))

        detected = getattr(info, "language", None)
        return TranscriptResult(
            segments=[s for s in segments if s.text],
            language=str(detected) if detected else None,
            engine_id=self.spec.engine_id,
            has_timestamps=bool(segments),
            raw={
                "model": self.spec.model_id,
                "language_probability": round(float(getattr(info, "language_probability", 0.0)), 4),
                "runtime_note": self.runtime_note,
            },
        )
