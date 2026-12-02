"""引擎注册表与能力契约测试（不需要任何模型权重）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from asr_transcriber.core import paths
from asr_transcriber.core.device import CPU_PROFILE
from asr_transcriber.core.models import AudioClip, Segment, TranscriptResult
from asr_transcriber.engines import registry
from asr_transcriber.engines.base import AsrEngine, EngineContext, EngineSpec
from asr_transcriber.engines.manager import capabilities_for


def test_builtin_specs_cover_two_families() -> None:
    specs = registry.list_specs()
    families = {spec.family for spec in specs}
    assert {"qwen3", "whisper"} <= families
    assert any(spec.engine_id == "qwen3-asr-1.7b" for spec in specs)
    assert any(spec.engine_id.startswith("faster-whisper") for spec in specs)


def test_same_family_models_share_adapter() -> None:
    qwen = [spec for spec in registry.list_specs() if spec.family == "qwen3"]
    assert len({spec.adapter for spec in qwen}) == 1


def test_capabilities_contract_qwen_vs_whisper() -> None:
    qwen = capabilities_for("qwen3-asr-1.7b")
    whisper = capabilities_for("faster-whisper-large-v3-turbo")
    assert qwen.native_timestamps is False  # 时间轴由对齐角色补
    assert qwen.max_audio_seconds is not None
    assert whisper.native_timestamps is True
    assert whisper.max_audio_seconds is None
    assert whisper.supports_language("ja") or whisper.supported_languages


def test_capabilities_language_support() -> None:
    caps = capabilities_for("qwen3-asr-1.7b")
    assert caps.supports_language("zh")
    assert caps.supports_language("en")
    assert caps.supports_language("ja")
    assert caps.supports_language("auto")


def test_unknown_engine_falls_back_to_default() -> None:
    spec = registry.get_spec("does-not-exist")
    assert spec.engine_id == "qwen3-asr-1.7b"


def test_zero_code_engine_extension(isolated_home: Path) -> None:
    """用户配置文件新增同家族型号：不改一行代码即可出现在引擎列表。"""
    override = paths.app_home() / "engines.local.json"
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text(
        json.dumps(
            {
                "engines": [
                    {
                        "engine_id": "qwen3-asr-future",
                        "adapter": "qwen3",
                        "family": "qwen3",
                        "model_id": "Qwen/Qwen3-ASR-Future-9B",
                        "display_name": "Qwen3-ASR 未来型号",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    registry.reset_for_tests()
    try:
        ids = {spec.engine_id for spec in registry.list_specs()}
        assert "qwen3-asr-future" in ids
        spec = registry.get_spec("qwen3-asr-future")
        assert spec.adapter == "qwen3"
        assert spec.model_id == "Qwen/Qwen3-ASR-Future-9B"
    finally:
        registry.reset_for_tests()


class _FakeEngine(AsrEngine):
    family = "fake"
    extra = "qwen"
    required_modules = ()

    def capabilities(self):  # type: ignore[no-untyped-def]
        return capabilities_for("qwen3-asr-1.7b")

    def _ensure_loaded(self) -> None:
        return

    def transcribe(self, audio, lang=None, *, want_timestamps=False, progress=None):  # type: ignore[no-untyped-def]
        return TranscriptResult(segments=[Segment("接口契约测试")], language="zh", engine_id="fake")


def test_custom_adapter_registration(tmp_path: Path) -> None:
    registry.register_adapter("fake-adapter", _FakeEngine)
    spec = EngineSpec(
        engine_id="fake-engine",
        display_name="Fake",
        family="fake",
        adapter="fake-adapter",
        model_id="fake/model",
        extra="qwen",
    )
    registry.register_spec(spec)
    engine = registry.create_engine(
        "fake-engine",
        EngineContext(device=CPU_PROFILE, model_dir=tmp_path),
    )
    result = engine.transcribe(AudioClip(tmp_path / "a.wav"))
    assert result.segments[0].text == "接口契约测试"


def test_engine_modules_do_not_import_torch_eagerly() -> None:
    """架构红线：GUI 导入引擎模块时不应连带加载 2GB 的 torch。"""
    code = (
        "import sys\n"
        "import asr_transcriber.engines.qwen3\n"
        "import asr_transcriber.engines.faster_whisper\n"
        "assert 'torch' not in sys.modules, 'torch 被提前导入了'\n"
        "assert 'qwen_asr' not in sys.modules\n"
        "print('ok')\n"
    )
    completed = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert completed.returncode == 0, completed.stderr
    assert "ok" in completed.stdout


def test_dependency_detection_reports_missing_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    import asr_transcriber.engines.base as base

    monkeypatch.setattr(base, "module_available", lambda name: False)
    missing = registry.missing_dependencies("qwen3-asr-1.7b")
    assert missing == ["qwen_asr", "torch"]
