"""自定义模型：本地目录校验、engines.local.json 注册、无效配置在列表中可见。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from asr_transcriber.core.config import engines_override_path
from asr_transcriber.engines import registry
from asr_transcriber.services import custom_models
from asr_transcriber.services.model_store import ensure_model


@pytest.fixture()
def fake_model(tmp_path: Path) -> Path:
    model = tmp_path / "my-qwen"
    model.mkdir()
    (model / "config.json").write_text('{"model_type": "qwen3_asr"}', encoding="utf-8")
    (model / "model.safetensors").write_bytes(b"0" * 64)
    return model


@pytest.fixture(autouse=True)
def clean_overrides():
    path = engines_override_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"engines": []}\n', encoding="utf-8")
    registry.reload_overrides()
    yield
    path.write_text('{"engines": []}\n', encoding="utf-8")
    registry.reload_overrides()


def test_add_local_model_appears_in_registry(fake_model: Path) -> None:
    info = custom_models.add_custom_model(
        base_engine_id="qwen3-asr-1.7b",
        source=str(fake_model),
        is_local=True,
        display_name="My Qwen",
    )
    specs = {spec.engine_id: spec for spec in registry.list_specs()}
    assert info.engine_id in specs
    assert specs[info.engine_id].model_id == str(fake_model.resolve())
    assert specs[info.engine_id].adapter == "qwen3"
    payload = json.loads(engines_override_path().read_text(encoding="utf-8"))
    assert payload["engines"][0]["model_id"] == str(fake_model.resolve())


def test_add_local_model_rejects_missing_config(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(custom_models.CustomModelError) as excinfo:
        custom_models.add_custom_model(
            base_engine_id="qwen3-asr-1.7b", source=str(empty), is_local=True
        )
    assert "config.json" in str(excinfo.value)


def test_add_hf_model_rejects_bad_repo_id() -> None:
    with pytest.raises(custom_models.CustomModelError) as excinfo:
        custom_models.add_custom_model(
            base_engine_id="qwen3-asr-1.7b", source="not-a-repo", is_local=False
        )
    assert "组织名/模型名" in str(excinfo.value)


def test_invalid_override_is_listed_not_dropped() -> None:
    path = engines_override_path()
    path.write_text(
        json.dumps(
            {
                "engines": [
                    {
                        "engine_id": "custom-broken",
                        "display_name": "Broken Model",
                        "adapter": "missing-adapter",
                        "model_id": "org/model",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    registry.reload_overrides()
    invalid = {item[0]: item for item in registry.invalid_overrides()}
    assert "custom-broken" in invalid
    assert "该模型架构需要扩展适配器" in invalid["custom-broken"][2]


def test_ensure_model_accepts_local_directory(fake_model: Path, tmp_path: Path) -> None:
    loaded = ensure_model(str(fake_model), tmp_path / "models")
    assert loaded == fake_model.resolve()


def test_ensure_model_local_directory_requires_weights(tmp_path: Path) -> None:
    model = tmp_path / "no-weights"
    model.mkdir()
    (model / "config.json").write_text("{}", encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        ensure_model(str(model), tmp_path / "models")
    assert "权重" in str(excinfo.value)
