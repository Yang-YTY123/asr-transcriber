"""按 extras 一键补装依赖（架构红线 #5：用户永远不用手敲 pip）。

优先使用 uv（锁定、快），机器上没有 uv 时回退 ``python -m pip``。
命令与输出都会写日志，GUI 里能实时看到。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
PYTORCH_INDEX = "https://download.pytorch.org/whl/cu128"

#: 找不到 pyproject.toml 时的兜底依赖表（与 pyproject 的 extras 保持一致）。
FALLBACK_EXTRAS: dict[str, tuple[str, ...]] = {
    "qwen": ("qwen-asr>=0.0.6", "torch>=2.7,<2.12", "torchaudio>=2.7,<2.12"),
    "whisper": ("faster-whisper>=1.1,<2",),
    "vad": ("silero-vad>=5.1,<7",),
    "align": ("qwen-asr>=0.0.6", "torch>=2.7,<2.12", "torchaudio>=2.7,<2.12"),
    "dev": ("pytest>=8.0",),
}


@dataclass
class InstallResult:
    ok: bool
    command: list[str]
    returncode: int
    output_tail: str
    error: str = ""


def python_executable() -> Path:
    return Path(sys.executable)


def project_root() -> Path | None:
    """定位源码根目录（含 pyproject.toml）；pip 安装场景可能不存在。"""
    candidates = [
        Path(__file__).resolve().parents[3],
        Path.cwd(),
        Path(sys.executable).resolve().parent.parent,
    ]
    for candidate in candidates:
        if (candidate / "pyproject.toml").is_file():
            return candidate
    return None


def find_uv() -> Path | None:
    """按可靠性顺序寻找 uv 可执行文件。"""
    env_uv = os.environ.get("UV_EXE")
    candidates: list[Path] = []
    if env_uv:
        candidates.append(Path(env_uv))
    root = project_root()
    if root is not None:
        candidates += [root / ".tools" / "uv.exe", root / ".tools" / "uv"]
    which = shutil.which("uv")
    if which:
        candidates.append(Path(which))
    candidates += [
        Path(sys.executable).parent / "uv.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "uvbin" / "uv.exe",
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def pip_available() -> bool:
    return subprocess.run(
        [str(python_executable()), "-m", "pip", "--version"],
        capture_output=True,
        text=True,
        creationflags=_no_window_flag(),
    ).returncode == 0


def requirements_for_extra(extra: str) -> list[str]:
    """读取 pyproject 中声明的 extras，过滤掉自引用。"""
    root = project_root()
    if root is not None:
        try:
            data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
            declared = data.get("project", {}).get("optional-dependencies", {}).get(extra)
            if declared:
                return [req for req in declared if not req.strip().startswith("asr-transcriber")]
        except (OSError, tomllib.TOMLDecodeError) as exc:
            log.debug("解析 pyproject extras 失败：%s", exc)
    return list(FALLBACK_EXTRAS.get(extra, ()))


def build_command(extra: str, *, upgrade: bool = False) -> tuple[list[str], str]:
    requirements = requirements_for_extra(extra)
    if not requirements:
        raise ValueError(f"未知的 extras：{extra}")

    uv = find_uv()
    if uv is not None:
        command = [str(uv), "pip", "install", "--python", str(python_executable())]
    elif pip_available():
        command = [str(python_executable()), "-m", "pip", "install", "--disable-pip-version-check"]
    else:
        raise RuntimeError("找不到 uv 或 pip，无法自动安装依赖。请重新运行启动脚本。")

    command += ["--index-url", DEFAULT_INDEX, "--extra-index-url", PYTORCH_INDEX]
    if upgrade:
        command.append("--upgrade")
    command += requirements
    return command, extra


def install_extra(
    extra: str,
    *,
    on_output: Callable[[str], None] | None = None,
    timeout: float = 3600.0,
) -> InstallResult:
    """安装某个 extras；返回结果而不抛异常，方便 GUI 展示。"""
    try:
        command, _ = build_command(extra)
    except (ValueError, RuntimeError) as exc:
        return InstallResult(False, [], -1, "", str(exc))

    log.info("一键安装依赖：%s", " ".join(command))
    if on_output:
        on_output("$ " + " ".join(command))

    env = os.environ.copy()
    env.setdefault("UV_LINK_MODE", "copy")
    env.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    tail: list[str] = []
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(project_root() or Path.cwd()),
            env=env,
            creationflags=_no_window_flag(),
        )
    except OSError as exc:
        return InstallResult(False, command, -1, "", str(exc))

    assert process.stdout is not None
    try:
        for line in process.stdout:
            line = line.rstrip()
            if not line:
                continue
            tail.append(line)
            if len(tail) > 200:
                tail.pop(0)
            log.debug("[ installer ] %s", line)
            if on_output:
                on_output(line)
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        return InstallResult(False, command, -1, "\n".join(tail), "安装超时")
    except Exception as exc:  # pragma: no cover
        process.kill()
        return InstallResult(False, command, -1, "\n".join(tail), str(exc))

    ok = returncode == 0
    if not ok:
        log.error("依赖安装失败（exit=%s），末尾输出：\n%s", returncode, "\n".join(tail[-20:]))
    else:
        log.info("依赖安装成功：extras[%s]", extra)
    return InstallResult(ok, command, returncode, "\n".join(tail), "" if ok else "安装命令返回非 0")


def _no_window_flag() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0
