"""VAD 切块阶段。

只在"音频长度超过引擎单次上限"时启用（架构红线：VAD 不是必经阶段）。
优先使用 silero-vad；依赖缺失或加载失败时退化为 numpy 能量检测，
保证没有 VAD extra 的机器也能完成转录。
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from asr_transcriber.core.device import DeviceProfile
from asr_transcriber.pipeline import wavio

log = logging.getLogger(__name__)

_SILERO_MODEL = None
_SILERO_LOCK = threading.Lock()


@dataclass(frozen=True)
class SpeechSpan:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def detect_speech(wav_path: Path, *, device: DeviceProfile | None = None) -> list[SpeechSpan]:
    """返回语音区间；任何失败都退化为能量检测而不是让任务失败。"""
    try:
        spans = _detect_silero(wav_path, device)
        if spans:
            log.info("silero-vad 检测到 %d 段语音", len(spans))
            return spans
        log.info("silero-vad 未检测到语音，改用能量检测复核")
    except Exception as exc:
        log.warning("silero-vad 不可用（%s），改用能量检测", exc)
    return _detect_energy(wav_path)


def _detect_silero(wav_path: Path, device: DeviceProfile | None) -> list[SpeechSpan]:
    global _SILERO_MODEL

    import torch
    from silero_vad import get_speech_timestamps, load_silero_vad

    with _SILERO_LOCK:
        if _SILERO_MODEL is None:
            _SILERO_MODEL = load_silero_vad()
            log.info("silero-vad 模型已加载")
        model = _SILERO_MODEL

    samples, rate = wavio.read_mono_float32(wav_path)
    if samples.size < rate // 2:
        return [SpeechSpan(0.0, samples.size / max(1, rate))]

    tensor = torch.from_numpy(samples)
    with torch.no_grad():
        raw = get_speech_timestamps(
            tensor,
            model,
            sampling_rate=rate,
            min_speech_duration_ms=250,
            min_silence_duration_ms=400,
            speech_pad_ms=120,
            return_seconds=True,
        )
    return [
        SpeechSpan(float(item["start"]), float(item["end"]))
        for item in raw
        if float(item["end"]) > float(item["start"])
    ]


def _detect_energy(wav_path: Path) -> list[SpeechSpan]:
    """无 silero 时的兜底：30ms 帧 RMS + 自适应阈值。"""
    import numpy as np

    samples, rate = wavio.read_mono_float32(wav_path)
    if samples.size == 0:
        return []
    frame = max(1, int(rate * 0.03))
    usable = (samples.size // frame) * frame
    if usable == 0:
        return [SpeechSpan(0.0, samples.size / max(1, rate))]

    frames = samples[:usable].reshape(-1, frame)
    rms = np.sqrt(np.mean(np.square(frames), axis=1) + 1e-10)
    noise = float(np.percentile(rms, 20))
    loud = float(np.percentile(rms, 90))
    threshold = max(0.004, noise * 2.5, loud * 0.12)

    active = rms > threshold
    spans: list[SpeechSpan] = []
    start_index: int | None = None
    for index, flag in enumerate(active):
        if flag and start_index is None:
            start_index = index
        elif not flag and start_index is not None:
            spans.append(SpeechSpan(start_index * 0.03, index * 0.03))
            start_index = None
    if start_index is not None:
        spans.append(SpeechSpan(start_index * 0.03, usable / rate))

    # 合并短停顿
    merged: list[SpeechSpan] = []
    for span in spans:
        if merged and span.start - merged[-1].end < 0.35:
            merged[-1] = SpeechSpan(merged[-1].start, span.end)
        else:
            merged.append(span)
    # 丢弃过短噪声
    merged = [s for s in merged if s.duration >= 0.2]
    log.info("能量检测到 %d 段语音（threshold=%.4f）", len(merged), threshold)
    return merged


def plan_chunks(
    spans: list[SpeechSpan],
    total_duration: float,
    max_seconds: float,
    *,
    min_seconds: float = 3.0,
) -> list[SpeechSpan]:
    """按静音点把音频切成不超过 ``max_seconds`` 的块。

    Args:
        spans: 语音区间（按时间升序）。
        total_duration: 音频总时长。
        max_seconds: 单块上限。
        min_seconds: 块的最短长度，避免切出大量碎片。

    Returns:
        覆盖整段音频的块区间（首尾相接，含其间静音）。
    """
    total = max(0.0, total_duration)
    if total <= 0:
        return []
    limit = max(1.0, float(max_seconds))
    if total <= limit:
        return [SpeechSpan(0.0, total)]

    cleaned = _merge_spans(spans, total)
    chunks: list[SpeechSpan] = []
    cursor = 0.0
    while cursor < total - 0.05:
        target = min(total, cursor + limit)
        if target >= total - 0.05:
            chunks.append(SpeechSpan(cursor, total))
            break
        # 静音搜索窗口：至少保留 min_seconds 的块长，且不能贴着 target 才找静音
        floor = max(cursor + min(min_seconds, limit * 0.5), target - limit * 0.25)
        floor = min(floor, target - 0.5)
        cut = _find_silence_cut(cleaned, cursor, target, max(cursor + 0.25, floor))
        if cut is None:
            cut = target
        cut = min(total, max(cut, cursor + 0.5))
        chunks.append(SpeechSpan(cursor, cut))
        cursor = cut

    # 合并过短的尾块；但合块后不能超过引擎上限
    if len(chunks) >= 2 and chunks[-1].duration < min_seconds:
        merged_duration = chunks[-1].end - chunks[-2].start
        if merged_duration <= limit:
            last = chunks.pop()
            prev = chunks.pop()
            chunks.append(SpeechSpan(prev.start, last.end))
    log.info("VAD 切块：%d 块（上限 %.0fs / 总长 %.1fs）", len(chunks), limit, total)
    return chunks


def _merge_spans(spans: list[SpeechSpan], total: float) -> list[SpeechSpan]:
    merged: list[SpeechSpan] = []
    for span in sorted(spans, key=lambda s: s.start):
        start = max(0.0, min(span.start, total))
        end = max(start, min(span.end, total))
        if merged and start - merged[-1].end < 0.3:
            merged[-1] = SpeechSpan(merged[-1].start, max(merged[-1].end, end))
        else:
            merged.append(SpeechSpan(start, end))
    return merged


def _find_silence_cut(
    spans: list[SpeechSpan],
    cursor: float,
    target: float,
    floor: float,
) -> float | None:
    """在 ``[floor, target]`` 里找最靠近 target 的静音中点。

    静音区间取 ``(本段语音结束, 下一段语音开始)`` 与 ``[floor, target]`` 的交集，
    这样即使静音起点早于 floor，也能在窗口内找到切口。
    """
    best: float | None = None
    for index, span in enumerate(spans):
        if span.start > target:
            break
        next_start = spans[index + 1].start if index + 1 < len(spans) else target
        silence_start = max(span.end, floor)
        silence_end = min(next_start, target)
        if silence_end - silence_start <= 0.1:
            continue
        candidate = (silence_start + silence_end) / 2
        if best is None or abs(target - candidate) < abs(target - best):
            best = candidate
    return best
