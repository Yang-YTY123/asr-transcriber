"""模型权重管理：从 hf-mirror 下载、sha256 校验、缺失/损坏自动修复。

设计要点：
- 权重统一落在 ``model_dir``（默认 ``%APPDATA%\\asr-transcriber\\models``），
  与源码目录解耦，可用环境变量迁移。
- 校验清单（文件大小 + sha256）写在模型目录，命中缓存后再次校验几乎是瞬时的。
- 下载使用 ``huggingface_hub.snapshot_download``，依赖 ``HF_ENDPOINT`` 指向镜像。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from asr_transcriber.core import paths
from asr_transcriber.core.env import hf_endpoint
from asr_transcriber.core.errors import ModelIntegrityError
from asr_transcriber.core.i18n import tr

log = logging.getLogger(__name__)

MANIFEST_NAME = ".asr-manifest.json"
_CHECKSUM_CACHE: dict[tuple[str, int, int], str] = {}

#: 已知仓库的必需文件。未知（自定义）仓库只做宽松校验。
MODEL_REQUIRED_FILES: dict[str, tuple[str, ...]] = {
    "Qwen/Qwen3-ASR-1.7B": (
        "config.json",
        "generation_config.json",
        "preprocessor_config.json",
        "tokenizer_config.json",
        "vocab.json",
        "merges.txt",
        "chat_template.json",
        "model.safetensors.index.json",
        "model-00001-of-00002.safetensors",
        "model-00002-of-00002.safetensors",
    ),
    "Qwen/Qwen3-ASR-0.6B": (
        "config.json",
        "generation_config.json",
        "preprocessor_config.json",
        "tokenizer_config.json",
        "vocab.json",
        "merges.txt",
        "model.safetensors",
    ),
    "Qwen/Qwen3-ForcedAligner-0.6B": (
        "config.json",
        "generation_config.json",
        "preprocessor_config.json",
        "tokenizer_config.json",
        "vocab.json",
        "merges.txt",
        "model.safetensors",
    ),
    "deepdml/faster-whisper-large-v3-turbo-ct2": (
        "config.json",
        "model.bin",
        "tokenizer.json",
        "vocabulary.json",
        "preprocessor_config.json",
    ),
    "Systran/faster-whisper-large-v3": (
        "config.json",
        "model.bin",
        "tokenizer.json",
        "vocabulary.json",
        "preprocessor_config.json",
    ),
}

ProgressCallback = Callable[[float, str], None]


@dataclass
class ModelStatus:
    """一次模型完整性检查的结果。"""

    repo_id: str
    path: Path
    present: bool
    complete: bool
    issues: list[str] = field(default_factory=list)
    total_bytes: int = 0

    @property
    def ok(self) -> bool:
        return self.present and self.complete

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_id": self.repo_id,
            "path": str(self.path),
            "present": self.present,
            "complete": self.complete,
            "issues": list(self.issues),
            "total_bytes": self.total_bytes,
        }


def slug_for(repo_id: str) -> str:
    """把 ``Qwen/Qwen3-ASR-1.7B`` 转成安全的目录名。"""
    return repo_id.replace("/", "--").replace(":", "-")


def local_model_path(repo_id: str, model_dir: Path | None = None) -> Path:
    base = model_dir or paths.default_model_dir()
    return base / slug_for(repo_id)


def required_files(repo_id: str) -> tuple[str, ...]:
    return MODEL_REQUIRED_FILES.get(repo_id, ())


def sha256_file(path: Path, *, chunk_size: int = 8 * 1024 * 1024) -> str:
    """流式计算文件 sha256（带 (size, mtime) 内存缓存）。"""
    stat = path.stat()
    key = (str(path), stat.st_size, int(stat.st_mtime))
    cached = _CHECKSUM_CACHE.get(key)
    if cached:
        return cached
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    value = digest.hexdigest()
    _CHECKSUM_CACHE[key] = value
    return value


def _manifest_path(model_path: Path) -> Path:
    return model_path / MANIFEST_NAME


def _read_manifest(model_path: Path) -> dict[str, Any]:
    path = _manifest_path(model_path)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_manifest(model_path: Path, repo_id: str, files: list[Path]) -> None:
    payload: dict[str, Any] = {
        "repo_id": repo_id,
        "generated_at": time.time(),
        "files": {},
    }
    for file in files:
        if not file.is_file():
            continue
        payload["files"][file.name] = {
            "size": file.stat().st_size,
            "sha256": sha256_file(file),
        }
    try:
        _manifest_path(model_path).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:  # pragma: no cover
        log.warning("写入模型校验清单失败：%s", exc)


def is_model_downloaded(repo_id: str, model_dir: Path | None = None) -> bool:
    """只检查必需文件是否存在且非空，不做哈希（启动路径用）。"""
    target = local_model_path(repo_id, model_dir)
    if not target.is_dir():
        return False
    files = required_files(repo_id)
    if not files:
        return any(target.glob("*.safetensors")) or any(target.glob("*.bin"))
    return all((target / name).is_file() and (target / name).stat().st_size > 0 for name in files)


def verify_model(
    repo_id: str,
    model_dir: Path | None = None,
    *,
    deep: bool = True,
    progress: ProgressCallback | None = None,
) -> ModelStatus:
    """校验模型完整性；``deep`` 时按清单比对 sha256。

    清单不存在（例如用户手工拷入权重）时，只要必需文件齐全就视为可用，
    并补写一份清单。
    """
    target = local_model_path(repo_id, model_dir)
    files = required_files(repo_id)
    status = ModelStatus(repo_id=repo_id, path=target, present=target.is_dir(), complete=False)
    if not target.is_dir():
        status.issues.append(tr("模型目录不存在"))
        return status

    if not files:
        files = tuple(p.name for p in target.glob("*.safetensors")) + tuple(
            p.name for p in target.glob("*.bin")
        )
        if not files:
            status.issues.append(tr("未找到模型权重文件"))
            return status

    missing: list[str] = []
    total = 0
    for name in files:
        file = target / name
        if not file.is_file() or file.stat().st_size == 0:
            missing.append(name)
        else:
            total += file.stat().st_size
    status.total_bytes = total
    if missing:
        status.issues.append(tr("缺少文件：") + ", ".join(missing))
        return status

    if deep:
        manifest = _read_manifest(target).get("files", {})
        to_hash = [target / name for name in files]
        for index, file in enumerate(to_hash):
            if progress:
                progress(index / max(1, len(to_hash)), tr("校验 {name}", name=file.name))
            expected = manifest.get(file.name, {}).get("sha256")
            actual = sha256_file(file)
            if expected and expected != actual:
                status.issues.append(tr("校验失败：{name}", name=file.name))
        if not manifest:
            _write_manifest(target, repo_id, to_hash)

    status.complete = not status.issues
    return status


class _PollingProgress:
    """在后台轮询目录体积，把 snapshot_download 的"黑盒"下载变成真实进度。"""

    def __init__(self, repo_id: str, target: Path, callback: ProgressCallback | None) -> None:
        self.repo_id = repo_id
        self.target = target
        self.callback = callback
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._expected = 0
        self._start_size = _dir_size(target)

    def __enter__(self) -> _PollingProgress:
        if self.callback is not None:
            self._expected = _expected_bytes(self.repo_id)
            self._thread = threading.Thread(target=self._run, name="model-download-progress", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.is_set():
            current = _dir_size(self.target)
            downloaded = max(0, current - self._start_size)
            if self._expected > 0:
                fraction = min(0.99, downloaded / self._expected)
                self.callback(
                    fraction,
                    tr("下载模型 {arg} / {arg2}", arg=_human_gb(downloaded), arg2=_human_gb(self._expected)),
                )
            else:
                self.callback(0.5, tr("下载模型 {arg}", arg=_human_gb(downloaded)))
            self._stop.wait(1.0)


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _human_gb(value: int) -> str:
    return f"{value / (1024**3):.2f} GB"


def _expected_bytes(repo_id: str) -> int:
    """通过仓库元数据估算下载总量；失败时返回 0（退化为不确定进度）。"""
    try:
        from huggingface_hub import HfApi

        info = HfApi(endpoint=hf_endpoint()).model_info(repo_id, files_metadata=True)
        return sum(int(sibling.size or 0) for sibling in (info.siblings or []))
    except Exception as exc:
        log.debug("获取模型体积失败（%s）：%s", repo_id, exc)
        return 0


# ---------------------------------------------------------------------------
# 直链下载兜底：hf-mirror 的 Hub API 偶发 429 限流，但 /resolve/ 直链可用。
# 支持 Range 断点续传、逐块进度与重试。
# ---------------------------------------------------------------------------
def _resolve_url(repo_id: str, filename: str) -> str:
    from urllib.parse import quote

    base = hf_endpoint().rstrip("/")
    return f"{base}/{repo_id}/resolve/main/{quote(filename)}"


def _head_size(url: str, timeout: float = 30.0) -> int:
    from urllib.request import Request, urlopen

    request = Request(url, method="HEAD", headers={"User-Agent": "asr-transcriber/0.1"})
    with urlopen(request, timeout=timeout) as response:
        return int(response.headers.get("Content-Length") or 0)


def _download_with_resume(
    url: str,
    destination: Path,
    *,
    expected_size: int = 0,
    on_bytes: Callable[[int], None] | None = None,
    retries: int = 3,
) -> None:
    """下载到文件；若已存在则尽量用 Range 续传。"""
    import time as _time
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            offset = destination.stat().st_size if destination.exists() else 0
            if expected_size and offset == expected_size:
                return
            if expected_size and offset > expected_size:
                destination.unlink(missing_ok=True)
                offset = 0

            headers = {"User-Agent": "asr-transcriber/0.1"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            request = Request(url, headers=headers)
            with urlopen(request, timeout=60) as response:
                status = getattr(response, "status", 200)
                append = status == 206 and offset > 0
                mode = "ab" if append else "wb"
                written = offset if append else 0
                with destination.open(mode) as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        written += len(chunk)
                        if on_bytes is not None:
                            on_bytes(written)
            if expected_size and destination.stat().st_size < expected_size:
                raise OSError(tr("下载不完整：{name}", name=destination.name))
            return
        except (HTTPError, URLError, OSError, TimeoutError) as exc:
            last_error = exc
            wait = min(30, 3 * attempt)
            log.warning("下载 %s 失败（第 %d 次）：%s，%ds 后重试", destination.name, attempt, exc, wait)
            _time.sleep(wait)
    raise OSError(tr("下载失败：{name}: {last_error}", name=destination.name, last_error=last_error))


def _download_direct(repo_id: str, target: Path, progress: ProgressCallback | None) -> None:
    """按必需文件清单从镜像直链下载（API 限流时的兜底路径）。"""
    files = required_files(repo_id)
    if not files:
        raise ModelIntegrityError(
            tr("未知模型仓库 {repo_id}，无法使用直链下载", repo_id=repo_id),
            detail=tr("请在 MODEL_REQUIRED_FILES 中登记该仓库的文件清单"),
        )

    sizes: dict[str, int] = {}
    for name in files:
        try:
            sizes[name] = _head_size(_resolve_url(repo_id, name))
        except Exception as exc:
            log.warning("获取文件大小失败（%s）：%s", name, exc)
            sizes[name] = 0
    total = sum(sizes.values())

    done = 0
    for index, name in enumerate(files):
        destination = target / name
        expected = sizes[name]
        if expected and destination.exists() and destination.stat().st_size == expected:
            done += expected
            if progress:
                progress(done / max(1, total), tr("已存在 {name}", name=name))
            continue

        def on_bytes(written: int, *, base: int = done, label: str = name) -> None:
            if progress and total > 0:
                progress(min(0.99, (base + written) / total), tr("下载 {label}", label=label))

        _download_with_resume(
            _resolve_url(repo_id, name),
            destination,
            expected_size=expected,
            on_bytes=on_bytes,
        )
        actual = destination.stat().st_size if destination.exists() else 0
        done += actual or expected
        if progress:
            progress(min(0.99, done / max(1, total)), tr("完成 {arg}/{arg2}：{name}", arg=index + 1, arg2=len(files), name=name))


def ensure_model(
    repo_id: str,
    model_dir: Path | None = None,
    *,
    progress: ProgressCallback | None = None,
    repair: bool = True,
) -> Path:
    """确保模型在本地可用，返回本地目录。

    缺失或校验失败时自动（重新）下载；``repair=False`` 时只报错不下载。
    下载优先走 ``snapshot_download``；遇到 API 限流/网络异常时自动改用直链下载。
    """
    target = local_model_path(repo_id, model_dir)
    local_candidate = Path(repo_id).expanduser()
    if local_candidate.is_dir():
        # 本地模型目录：跳过 Hugging Face 下载，只做轻量结构检查。
        if not (local_candidate / "config.json").is_file():
            raise ModelIntegrityError(
                tr("本地模型目录缺少 config.json：{path}", path=local_candidate),
                detail=str(local_candidate),
            )
        weights = [
            item
            for item in local_candidate.iterdir()
            if item.is_file() and item.suffix.lower() in {".safetensors", ".bin", ".gguf", ".pt", ".pth"}
        ]
        if not weights:
            raise ModelIntegrityError(
                tr("本地模型目录里没有权重文件：{path}", path=local_candidate),
                detail=str(local_candidate),
            )
        if progress:
            progress(1.0, tr("使用本地模型目录"))
        return local_candidate

    if is_model_downloaded(repo_id, model_dir):
        if progress:
            progress(1.0, tr("模型已就绪"))
        return target

    if not repair:
        raise ModelIntegrityError(tr("模型 {repo_id} 未下载完成", repo_id=repo_id), detail=str(target))

    # 损坏文件先删掉，避免 snapshot 认为已完整
    if target.is_dir():
        for name in required_files(repo_id):
            file = target / name
            try:
                if file.is_file() and file.stat().st_size == 0:
                    file.unlink()
            except OSError:
                pass

    log.info("开始下载模型 %s → %s（镜像 %s）", repo_id, target, hf_endpoint())
    paths.ensure_dir(target)
    snapshot_error: Exception | None = None
    force_direct = os.environ.get("ASR_FORCE_DIRECT") == "1"
    if force_direct:
        if progress:
            progress(0.0, tr("使用直链下载（ASR_FORCE_DIRECT=1）"))
        _download_direct(repo_id, target, progress)
    else:
        try:
            from huggingface_hub import snapshot_download

            with _PollingProgress(repo_id, target, progress):
                snapshot_download(
                    repo_id=repo_id,
                    local_dir=str(target),
                    max_workers=4,
                    # README 与 .gitattributes 对推理无用，少下几 MB
                    ignore_patterns=["*.md", ".gitattributes", "*.gitkeep"],
                )
                if progress:
                    progress(1.0, tr("下载完成，正在校验"))
        except Exception as exc:
            snapshot_error = exc
            log.warning("snapshot_download 失败（%s），改用直链下载兜底", exc)
            if progress:
                progress(0.0, tr("镜像 API 限流，切换直链下载…"))
            try:
                _download_direct(repo_id, target, progress)
            except Exception as direct_exc:
                raise ModelIntegrityError(
                    tr("模型下载失败：{repo_id}", repo_id=repo_id),
                    detail=tr("{direct_exc}\n（snapshot: {snapshot_error}）\n镜像：{arg}", direct_exc=direct_exc, snapshot_error=snapshot_error, arg=hf_endpoint()),
                ) from direct_exc

    status = verify_model(repo_id, model_dir, deep=True, progress=progress)
    if not status.complete:
        raise ModelIntegrityError(
            tr("模型校验失败：{repo_id}", repo_id=repo_id),
            detail="; ".join(status.issues),
        )
    log.info("模型就绪：%s（%.2f GB）", repo_id, status.total_bytes / (1024**3))
    return target


def delete_model(repo_id: str, model_dir: Path | None = None) -> None:
    """删除本地模型（供自检"重新下载"使用）。"""
    import shutil

    target = local_model_path(repo_id, model_dir)
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
