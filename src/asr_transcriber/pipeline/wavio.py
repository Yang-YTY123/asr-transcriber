"""WAV 读写：只依赖标准库，避免为切片引入额外解码依赖。"""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WavInfo:
    frames: int
    sample_rate: int
    channels: int
    sample_width: int

    @property
    def duration(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return self.frames / self.sample_rate


def wav_info(path: Path) -> WavInfo:
    with wave.open(str(path), "rb") as handle:
        return WavInfo(
            frames=handle.getnframes(),
            sample_rate=handle.getframerate(),
            channels=handle.getnchannels(),
            sample_width=handle.getsampwidth(),
        )


def slice_wav(source: Path, destination: Path, start: float, end: float) -> Path:
    """截取 ``[start, end)`` 秒写入新文件（采样点对齐，不重采样）。"""
    with wave.open(str(source), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        width = reader.getsampwidth()
        total = reader.getnframes()
        start_frame = max(0, round(start * rate))
        end_frame = min(total, round(end * rate))
        if end_frame <= start_frame:
            end_frame = min(total, start_frame + 1)
        reader.setpos(start_frame)
        payload = reader.readframes(end_frame - start_frame)

    destination.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destination), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(payload)
    return destination


def read_mono_float32(path: Path):
    """读取为 numpy float32 单声道（仅用于 VAD 分析）。"""
    import numpy as np

    with wave.open(str(path), "rb") as reader:
        channels = reader.getnchannels()
        width = reader.getsampwidth()
        rate = reader.getframerate()
        frames = reader.readframes(reader.getnframes())

    dtype = {1: np.uint8, 2: np.int16, 4: np.int32}.get(width)
    if dtype is None:
        raise ValueError(f"不支持的 WAV 位深：{width * 8} bit")
    samples = np.frombuffer(frames, dtype=dtype).astype(np.float32)
    samples = (samples - 128.0) / 128.0 if dtype is np.uint8 else samples / float(np.iinfo(dtype).max)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, rate
