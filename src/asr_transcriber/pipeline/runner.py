"""转录管道：把与模型无关的各个阶段串起来。

    解码归一 → VAD 切块(按需) → ASR 识别 → 对齐打轴(可选) → 清洗 → 写文件

每个阶段都是独立模块；本文件只负责编排、进度加权与资源清理。
"""

from __future__ import annotations

import logging
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from asr_transcriber.core import paths
from asr_transcriber.core.errors import AudioDecodeError, TaskCancelled
from asr_transcriber.core.i18n import tr
from asr_transcriber.core.models import EngineCapabilities, LanguageMode, MediaKind, Segment
from asr_transcriber.engines.base import AsrEngine
from asr_transcriber.pipeline import align, cleanup, decode, recognize, vad, writers
from asr_transcriber.pipeline.events import (
    STAGE_ALIGN,
    STAGE_EXTRACT,
    STAGE_INFER,
    STAGE_WRITE,
    ProgressCallback,
    ProgressEvent,
)
from asr_transcriber.pipeline.vad import SpeechSpan
from asr_transcriber.roles.base import AlignerProtocol
from asr_transcriber.services import outputs

log = logging.getLogger(__name__)

# 阶段进度区间（与设计稿一致：抽轨 0–5%、推理 5–90%、对齐 90–95%、写入 95–100%）
_EXTRACT_END = 0.05
_INFER_END = 0.90
_ALIGN_END = 0.95


@dataclass
class PipelineOptions:
    """一次转录的可调参数（全部来自用户设置）。"""

    language_mode: LanguageMode = "auto"
    want_srt: bool = True
    max_cue_chars: int = 42
    output_dir: Path | None = None
    keep_temp: bool = False


@dataclass
class PipelineResult:
    """管道产物：文本 + 时间轴 + 落盘路径。"""

    text: str
    segments: list[Segment]
    cues: list[writers.Cue]
    language: str | None
    engine_id: str
    aligner_id: str | None
    media_kind: MediaKind
    duration: float
    output_txt: Path
    output_srt: Path | None
    estimated_timestamps: bool = False
    notes: list[str] = field(default_factory=list)
    capabilities: EngineCapabilities | None = None
    elapsed_seconds: float = 0.0


class TranscriptionPipeline:
    """编排一次完整的转录任务。"""

    def __init__(
        self,
        engine: AsrEngine,
        aligner: AlignerProtocol | None,
        options: PipelineOptions,
        *,
        on_progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.engine = engine
        self.aligner = aligner
        self.options = options
        self.on_progress = on_progress
        self.cancel_event = cancel_event
        self._total = 0.0
        self._temp_dir: Path | None = None

    # ---- 进度 ------------------------------------------------------------
    def _emit(
        self,
        stage: str,
        fraction: float,
        processed: float = 0.0,
        message: str = "",
    ) -> None:
        if self.on_progress is None:
            return
        self.on_progress(
            ProgressEvent(
                stage=stage,
                fraction=max(0.0, min(1.0, fraction)),
                processed_seconds=max(0.0, processed),
                total_seconds=self._total,
                message=message,
            )
        )

    def _check_cancel(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise TaskCancelled()

    # ---- 主流程 ----------------------------------------------------------
    def run(self, source: Path) -> PipelineResult:
        started = time.perf_counter()
        source = Path(source)
        self._temp_dir = paths.make_temp_dir(prefix=f"task-{secrets.token_hex(4)}-")
        try:
            media = decode.probe(source)
            self._total = max(0.1, media.duration)
            self._emit(STAGE_EXTRACT, 0.0, 0.0, tr("读取媒体信息"))
            log.info(
                tr("任务开始：%s（%s，%.1fs，音轨=%s，视频=%s）"),
                source.name,
                media.media_kind,
                media.duration,
                media.audio_codec,
                media.has_video,
            )

            wav_path = self._temp_dir / "audio.wav"
            self._emit(STAGE_EXTRACT, 0.01, 0.0, tr("抽取音轨"))

            def extract_progress(fraction: float) -> None:
                self._emit(
                    STAGE_EXTRACT,
                    _EXTRACT_END * max(0.0, min(1.0, fraction)),
                    0.0,
                    tr("抽取音轨"),
                )

            decode.extract_audio(
                source,
                wav_path,
                duration=media.duration,
                on_progress=extract_progress,
                cancel_event=self.cancel_event,
            )
            self._check_cancel()
            self._emit(STAGE_EXTRACT, _EXTRACT_END, 0.0, tr("音轨就绪"))

            caps = self.engine.capabilities()
            chunks = self._plan_chunks(wav_path, media.duration, caps)
            language = self._language_code()

            outcome = recognize.run(
                self.engine,
                wav_path,
                chunks,
                language=language,
                temp_dir=self._temp_dir,
                want_timestamps=caps.native_timestamps and self.options.want_srt,
                on_chunk=lambda processed, total, message: self._emit(
                    STAGE_INFER,
                    _EXTRACT_END + (_INFER_END - _EXTRACT_END) * (processed / max(0.001, total)),
                    processed,
                    message,
                ),
                cancel_event=self.cancel_event,
            )
            self._emit(STAGE_INFER, _INFER_END, media.duration, tr("识别完成"))
            self._check_cancel()
            if not outcome.pieces:
                from asr_transcriber.core.errors import AsrTranscriberError

                raise AsrTranscriberError(tr("没有识别到语音内容（可能是纯音乐、静音或音量过低）"))

            segments, aligner_id, estimated, notes = self._align_if_needed(outcome, language)
            segments = cleanup.clean_segments(segments)
            text = cleanup.build_text(segments)

            self._emit(STAGE_WRITE, 0.95, media.duration, tr("写入文件"))
            cues: list[writers.Cue] = []
            if self.options.want_srt:
                cues = writers.build_cues(segments, max_chars=self.options.max_cue_chars)
            output_dir = self.options.output_dir or paths.default_output_dir()
            txt_path, srt_path = outputs.write_outputs(
                output_dir,
                source.stem,
                text,
                cues,
                want_srt=self.options.want_srt,
            )
            self._emit(STAGE_WRITE, 1.0, media.duration, tr("完成"))

            result = PipelineResult(
                text=text,
                segments=segments,
                cues=cues,
                language=outcome.language,
                engine_id=self.engine.spec.engine_id,
                aligner_id=aligner_id,
                media_kind="video" if media.has_video else "audio",
                duration=media.duration,
                output_txt=txt_path,
                output_srt=srt_path,
                estimated_timestamps=estimated,
                notes=list(dict.fromkeys(notes + outcome.notes)),
                capabilities=caps,
                elapsed_seconds=time.perf_counter() - started,
            )
            log.info(
                tr("任务完成：%s，%d 字，耗时 %.1fs，输出=%s"),
                source.name,
                len(text),
                result.elapsed_seconds,
                txt_path,
            )
            return result
        finally:
            if self._temp_dir is not None:
                if self.options.keep_temp:
                    log.info("保留临时目录：%s", self._temp_dir)
                else:
                    shutil.rmtree(self._temp_dir, ignore_errors=True)

    # ---- 阶段实现 --------------------------------------------------------
    def _plan_chunks(self, wav_path: Path, duration: float, caps: EngineCapabilities) -> list[SpeechSpan]:
        """规划识别块。

        除了引擎的硬上限 ``max_audio_seconds``，还会参考 ``preferred_chunk_seconds``：
        没有流式回调的引擎（如 Qwen3-ASR）用小块才能把真实进度反馈给界面。
        """
        limits = [value for value in (caps.max_audio_seconds, caps.preferred_chunk_seconds) if value]
        limit = min(limits) if limits else None
        if limit is None or duration <= limit:
            return [SpeechSpan(0.0, duration)]

        self._emit(STAGE_EXTRACT, 0.05, 0.0, tr("语音检测（长音频切块）"))
        spans = vad.detect_speech(wav_path, device=self.engine.context.device)
        chunks = vad.plan_chunks(spans, duration, limit)
        if not chunks:
            raise AudioDecodeError(tr("未能规划出可处理的音频块"))
        self._emit(STAGE_EXTRACT, 0.05, 0.0, tr("切分为 {arg} 块", arg=len(chunks)))
        return chunks

    def _language_code(self) -> str | None:
        mode = self.options.language_mode
        return None if mode in (None, "", "auto") else str(mode)

    def _align_if_needed(
        self,
        outcome: recognize.RecognitionOutcome,
        language: str | None,
    ) -> tuple[list[Segment], str | None, bool, list[str]]:
        if not self.options.want_srt:
            return [piece.segment for piece in outcome.pieces], None, False, []

        if outcome.has_timestamps and all(piece.segment.has_timing for piece in outcome.pieces):
            log.info("引擎原生时间戳可用，跳过对齐阶段")
            return [piece.segment for piece in outcome.pieces], None, False, []

        self._emit(STAGE_ALIGN, _INFER_END, self._total, tr("对齐打轴"))

        def align_progress(done: int, total: int, message: str) -> None:
            fraction = _INFER_END + (_ALIGN_END - _INFER_END) * (done / max(1, total))
            self._emit(STAGE_ALIGN, fraction, self._total, message)

        aligned = align.run(
            outcome.pieces,
            self.aligner,
            language=language or outcome.language,
            on_progress=align_progress,
            cancel_event=self.cancel_event,
        )
        self._emit(STAGE_ALIGN, _ALIGN_END, self._total, tr("对齐完成"))
        return aligned.segments, aligned.aligner_id, aligned.estimated, aligned.notes
