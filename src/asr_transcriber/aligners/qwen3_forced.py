"""Qwen3-ForcedAligner 对齐角色实现（与具体 ASR 引擎完全解耦）。"""

from __future__ import annotations

import logging
from typing import Any

from asr_transcriber.core.errors import AlignmentError
from asr_transcriber.core.models import AudioClip, Word
from asr_transcriber.roles.base import AlignerCapabilities, RoleContext, RoleSpec
from asr_transcriber.roles.registry import ALIGNER, register_role
from asr_transcriber.services import model_store

log = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "Qwen/Qwen3-ForcedAligner-0.6B"

#: 对齐器只支持 11 种语言，超出时由管道决定是否使用估算时间轴
_ALIGNER_LANGUAGES: tuple[str, ...] = ("zh", "en", "yue", "ja", "ko", "fr", "de", "es", "ru", "pt", "it")

_QWEN_LANGUAGE_NAMES = {
    "zh": "Chinese",
    "en": "English",
    "ja": "Japanese",
    "yue": "Cantonese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "ru": "Russian",
    "pt": "Portuguese",
    "it": "Italian",
}


class Qwen3ForcedAlignerAdapter:
    """把 ``qwen_asr.Qwen3ForcedAligner`` 包装成"对齐角色"。"""

    def __init__(self, context: RoleContext, model_id: str = DEFAULT_MODEL_ID) -> None:
        self.context = context
        self.model_id = model_id
        self._model: Any | None = None
        self._loaded = False
        #: 由 EngineManager 注入的下载/加载进度回调
        self.load_progress = None

    # ---- 能力 ------------------------------------------------------------
    def capabilities(self) -> AlignerCapabilities:
        return AlignerCapabilities(
            aligner_id="qwen3-forced-aligner",
            display_name="Qwen3-ForcedAligner-0.6B",
            languages=_ALIGNER_LANGUAGES,
            max_audio_seconds=300.0,
            unit="char",
            notes="单段音频最长约 5 分钟，管道会按 VAD 切片对齐后再拼回全局时间轴。",
        )

    # ---- 生命周期 --------------------------------------------------------
    def load(self) -> None:
        if self._loaded and self._model is not None:
            return
        try:
            import torch
            from qwen_asr import Qwen3ForcedAligner
        except ImportError as exc:  # pragma: no cover - 取决于安装
            raise AlignmentError(
                "缺少对齐模型依赖（qwen-asr / torch），无法生成时间轴",
                detail=str(exc),
            ) from exc

        path = model_store.ensure_model(
            self.model_id,
            self.context.model_dir,
            progress=self.load_progress,
        )
        use_cuda = self.context.device.is_gpu
        dtype = torch.float16 if use_cuda else torch.float32
        log.info("加载对齐模型 %s（%s）", self.model_id, self.context.device.label)
        try:
            self._model = Qwen3ForcedAligner.from_pretrained(
                str(path),
                dtype=dtype,
                device_map="cuda:0" if use_cuda else "cpu",
            )
        except Exception as exc:
            raise AlignmentError("对齐模型加载失败", detail=str(exc)) from exc
        self._loaded = True

    def unload(self) -> None:
        self._model = None
        self._loaded = False
        _release_cuda_cache()

    # ---- 对齐 ------------------------------------------------------------
    def align(self, audio: AudioClip, text: str, language: str | None = None) -> list[Word]:
        text = text.strip()
        if not text:
            return []
        self.load()
        assert self._model is not None

        kwargs: dict[str, Any] = {"audio": str(audio.path), "text": text}
        qwen_lang = _QWEN_LANGUAGE_NAMES.get((language or "").lower())
        if qwen_lang is None:
            # qwen_asr 的 align() 要求必填 language：按文本内容兜底，避免 TypeError
            qwen_lang = "Chinese" if _looks_chinese(text) else "English"
        kwargs["language"] = qwen_lang
        try:
            raw = self._model.align(**kwargs)
        except Exception as exc:
            raise AlignmentError(
                "对齐失败（文本与音频可能不匹配）",
                detail=str(exc),
            ) from exc

        words = _extract_words(raw)
        if not words:
            log.warning("对齐器返回空时间轴：%s", text[:30])
        offset = audio.offset
        return [Word(w.text, w.start + offset, w.end + offset) for w in words]


def _extract_words(raw: Any) -> list[Word]:
    """兼容不同版本/不同后端的返回结构，尽量取出 (text,start,end)。

    qwen_asr 0.0.6 的 ``align()`` 返回 ``list[ForcedAlignResult]``；每个
    ``ForcedAlignResult`` 带 ``.items`` 且可迭代，元素是
    ``ForcedAlignItem(text, start_time, end_time)``。
    """
    if raw is None:
        return []
    items: Any = raw
    if isinstance(raw, (list, tuple)):
        if not raw:
            return []
        first = raw[0]
        if isinstance(first, (list, tuple)):
            items = first
        elif hasattr(first, "items") and not isinstance(first, dict):
            items = first.items
        elif hasattr(first, "text"):
            items = raw
        else:
            try:
                items = list(first)
            except TypeError:
                items = raw
    elif not hasattr(raw, "text"):
        try:
            items = list(raw)
        except TypeError:
            items = [raw]

    words: list[Word] = []
    for item in items:
        text, start, end = _coerce_item(item)
        if text and start is not None and end is not None and end >= start:
            words.append(Word(text, float(start), float(end)))
    return words


def _looks_chinese(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def _coerce_item(item: Any) -> tuple[str, float | None, float | None]:
    if isinstance(item, dict):
        return (
            str(item.get("text") or item.get("word") or ""),
            _first_float(item.get("start_time"), item.get("start")),
            _first_float(item.get("end_time"), item.get("end")),
        )
    text = str(getattr(item, "text", "") or getattr(item, "word", "") or "")
    start = _first_float(getattr(item, "start_time", None), getattr(item, "start", None))
    end = _first_float(getattr(item, "end_time", None), getattr(item, "end", None))
    return text, start, end


def _first_float(*values: Any) -> float | None:
    for value in values:
        parsed = _as_float(value)
        if parsed is not None:
            return parsed
    return None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _release_cuda_cache() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # pragma: no cover
        pass


def _factory(context: RoleContext) -> Qwen3ForcedAlignerAdapter:
    model_id = str(context.options.get("model_id") or DEFAULT_MODEL_ID)
    return Qwen3ForcedAlignerAdapter(context, model_id)


register_role(
    RoleSpec(
        role=ALIGNER,
        role_id="qwen3-forced-aligner",
        display_name="Qwen3-ForcedAligner-0.6B",
        factory=_factory,
        extra="align",
        required_modules=("qwen_asr", "torch"),
        description="Qwen3 系列对齐模型，支持 11 种语言、字级时间戳",
        model_id=DEFAULT_MODEL_ID,
    )
)
