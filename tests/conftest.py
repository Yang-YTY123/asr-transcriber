"""测试公共 fixture：隔离用户目录、生成测试音频。"""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """每个测试使用独立的用户数据目录，避免污染真实配置。"""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ASR_TRANSCRIBER_HOME", str(home))
    monkeypatch.setenv("ASR_TRANSCRIBER_OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("ASR_TRANSCRIBER_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_ENDPOINT", raising=False)
    return home


@pytest.fixture
def sample_wav(tmp_path: Path) -> Path:
    """3 秒 16kHz 单声道测试音频（静音 + 正弦波，模拟语音能量分布）。"""
    path = tmp_path / "sample.wav"
    rate = 16000
    duration = 3.0
    samples = np.zeros(int(rate * duration), dtype=np.int16)
    tone = (np.sin(2 * np.pi * 220 * np.arange(rate, dtype=np.float32) / rate) * 8000).astype(np.int16)
    samples[rate // 2 : rate // 2 + rate] = tone
    samples[2 * rate : 2 * rate + rate // 2] = tone[: rate // 2]
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(samples.tobytes())
    return path


@pytest.fixture
def sample_mp4(tmp_path: Path, sample_wav: Path) -> Path:
    """由测试音频合成短视频，验证"视频先抽音轨"链路。"""
    ffmpeg = _which_ffmpeg()
    if ffmpeg is None:
        pytest.skip("未找到 ffmpeg")
    path = tmp_path / "sample.mp4"
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x240:r=10",
        "-i",
        str(sample_wav),
        "-shortest",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(path),
    ]
    completed = subprocess.run(command, capture_output=True)
    if completed.returncode != 0:
        pytest.skip("ffmpeg 无法编码测试视频")
    return path


def _which_ffmpeg() -> str | None:
    import shutil

    return shutil.which("ffmpeg")
