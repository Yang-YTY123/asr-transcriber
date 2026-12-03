"""首次启动自检：检测环境并给出一键修复动作。

检查项与修复动作都在 GUI 内完成，用户不需要命令行。
"""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from asr_transcriber.core import paths
from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.device import cuda_diagnostics
from asr_transcriber.core.i18n import tr
from asr_transcriber.engines import registry
from asr_transcriber.roles.registry import ALIGNER, role_available
from asr_transcriber.roles.registry import get_spec as get_role_spec
from asr_transcriber.services import deps, model_store

log = logging.getLogger(__name__)

Status = str  # ok | warn | fail

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_FAIL = "fail"

ProgressFn = Callable[[str, float, str], None]


@dataclass
class CheckResult:
    """单项自检结果。"""

    check_id: str
    title: str
    status: Status
    detail: str = ""
    repair_action: str | None = None
    repair_label: str = ""
    data: dict[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def blocking(self) -> bool:
        return self.status == STATUS_FAIL


@dataclass
class RepairResult:
    ok: bool
    message: str
    check_id: str = ""


def _check_ffmpeg() -> CheckResult:
    try:
        from asr_transcriber.pipeline import decode

        ffmpeg = decode.find_ffmpeg()
        ffprobe = decode.find_ffprobe()
        version = _first_line([ffmpeg, "-version"])
        return CheckResult(
            "ffmpeg",
            "ffmpeg / ffprobe",
            STATUS_OK,
            f"{version}\nffmpeg: {ffmpeg}",
            data={"ffmpeg": ffmpeg, "ffprobe": ffprobe},
        )
    except Exception as exc:
        return CheckResult(
            "ffmpeg",
            "ffmpeg / ffprobe",
            STATUS_FAIL,
            tr("未找到 ffmpeg：{exc}", exc=exc),
            repair_action="install_ffmpeg",
            repair_label=tr("尝试自动安装"),
        )


def _check_python() -> CheckResult:
    version = ".".join(str(part) for part in sys.version_info[:3])
    venv = sys.prefix != sys.base_prefix
    detail = tr("Python {version}（{arg}）\n解释器：{executable}", version=version, arg=tr('虚拟环境') if venv else tr('系统环境'), executable=sys.executable)
    if sys.version_info[:2] != (3, 12):
        return CheckResult(
            "python",
            tr("Python 运行时"),
            STATUS_WARN,
            detail + tr("\n建议使用 Python 3.12（本项目的锁定版本）"),
        )
    return CheckResult("python", tr("Python 运行时"), STATUS_OK, detail)


def _check_torch(config: AppConfig) -> tuple[CheckResult, dict[str, object]]:
    if importlib.util.find_spec("torch") is None:
        return (
            CheckResult(
                "torch",
                "PyTorch / CUDA",
                STATUS_FAIL,
                tr("未安装 PyTorch，无法运行 Qwen3-ASR 引擎。"),
                repair_action="install_qwen",
                repair_label=tr("一键安装 GPU 依赖"),
            ),
            {"torch_installed": False},
        )

    info = cuda_diagnostics()
    if not info.get("cuda_available"):
        detail = tr(
            "torch {version}（CUDA 编译版本：{built}）\n"
            "未检测到可用 CUDA，将自动使用 CPU int8 推理——速度会明显变慢。",
            version=info.get("torch_version"),
            built=info.get("cuda_built"),
        )
        if info.get("error"):
            detail += tr("\n诊断信息：{arg}", arg=info["error"])
        return (
            CheckResult(
                "torch",
                "PyTorch / CUDA",
                STATUS_WARN,
                detail,
                repair_action="recheck_cuda",
                repair_label=tr("重新检测"),
                data=info,
            ),
            info,
        )

    detail = (
        f"torch {info.get('torch_version')}（CUDA {info.get('cuda_built')}）\n"
        f"GPU：{info.get('device_name')} · {info.get('vram_gb')} GB · FP16"
    )
    return (
        CheckResult("torch", "PyTorch / CUDA", STATUS_OK, detail, data=info),
        info,
    )


def _check_engine_deps(config: AppConfig) -> CheckResult:
    engine_id = config.engine_id
    spec = registry.get_spec(engine_id)
    missing = registry.missing_dependencies(engine_id)
    if missing:
        return CheckResult(
            "engine_deps",
            tr("引擎依赖：{display_name}", display_name=spec.localized_name),
            STATUS_FAIL,
            tr("缺少 Python 包：{arg}", arg=', '.join(missing)),
            repair_action=f"install_{spec.extra}",
            repair_label=tr("一键安装 extras[{extra}]", extra=spec.extra),
            data={"extra": spec.extra, "engine_id": engine_id},
        )
    return CheckResult(
        "engine_deps",
        tr("引擎依赖：{display_name}", display_name=spec.localized_name),
        STATUS_OK,
        tr("依赖齐全（extras[{extra}]）", extra=spec.extra),
        data={"extra": spec.extra, "engine_id": engine_id},
    )


def _check_aligner_deps(config: AppConfig) -> CheckResult:
    if not config.srt_enabled:
        return CheckResult("aligner_deps", tr("对齐器依赖"), STATUS_OK, tr("SRT 已关闭，不需要对齐器"))
    try:
        caps = registry.capabilities_for(config.engine_id)
        if caps.native_timestamps:
            return CheckResult(
                "aligner_deps",
                tr("对齐器依赖"),
                STATUS_OK,
                tr("当前引擎原生输出时间戳，不需要对齐器"),
            )
    except Exception:
        pass
    spec = get_role_spec(ALIGNER, "qwen3-forced-aligner")
    if role_available(ALIGNER, spec.role_id):
        return CheckResult(
            "aligner_deps",
            tr("对齐角色：{display_name}", display_name=spec.localized_name),
            STATUS_OK,
            tr("对齐器依赖齐全（用于给无时间戳引擎打轴）"),
        )
    missing = [name for name in spec.required_modules if importlib.util.find_spec(name) is None]
    return CheckResult(
        "aligner_deps",
        tr("对齐角色：{display_name}", display_name=spec.localized_name),
        STATUS_FAIL,
        tr("缺少 Python 包：{arg}", arg=', '.join(missing)),
        repair_action=f"install_{spec.extra}",
        repair_label=tr("一键安装 extras[{extra}]", extra=spec.extra),
        data={"extra": spec.extra},
    )


def _check_model(
    *,
    check_id: str,
    title: str,
    repo_id: str,
    model_dir: Path,
    deep: bool,
    progress: ProgressFn | None,
) -> CheckResult:
    if not repo_id:
        return CheckResult(check_id, title, STATUS_WARN, tr("未配置模型仓库"))
    try:
        def on_progress(fraction: float, message: str) -> None:
            if progress:
                progress(check_id, fraction, message)

        status = model_store.verify_model(repo_id, model_dir, deep=deep, progress=on_progress)
    except Exception as exc:
        return CheckResult(
            check_id,
            title,
            STATUS_FAIL,
            tr("校验失败：{exc}", exc=exc),
            repair_action="download_models",
            repair_label=tr("重新下载"),
        )
    size = f"{status.total_bytes / (1024**3):.2f} GB"
    if status.ok:
        return CheckResult(check_id, title, STATUS_OK, tr("{repo_id}\n校验通过 · {size}", repo_id=repo_id, size=size))
    detail = tr("{repo_id}\n状态：缺文件或校验失败\n", repo_id=repo_id) + ("\n".join(status.issues) if status.issues else tr("未下载"))
    return CheckResult(
        check_id,
        title,
        STATUS_FAIL,
        detail,
        repair_action="download_models",
        repair_label=tr("自动下载/修复"),
        data={"repo_id": repo_id},
    )


def _check_output_dir(config: AppConfig) -> CheckResult:
    target = config.resolved_output_dir()
    try:
        paths.ensure_dir(target)
        probe = target / ".asr-write-test.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return CheckResult("output_dir", tr("输出目录"), STATUS_OK, str(target))
    except Exception as exc:
        return CheckResult(
            "output_dir",
            tr("输出目录"),
            STATUS_FAIL,
            tr("无法写入：{target}\n{exc}", target=target, exc=exc),
            repair_action="create_output_dir",
            repair_label=tr("重建输出目录"),
        )


def _check_gui() -> CheckResult:
    missing = [name for name in ("PySide6", "qfluentwidgets") if importlib.util.find_spec(name) is None]
    if missing:
        return CheckResult(
            "gui",
            tr("界面组件"),
            STATUS_WARN,
            tr("缺少：{arg}（将使用内置简化样式）", arg=', '.join(missing)),
        )
    return CheckResult("gui", tr("界面组件"), STATUS_OK, tr("PySide6 + qfluentwidgets 已就绪"))


def run_checks(
    config: AppConfig,
    *,
    deep_models: bool = True,
    listener: Callable[[CheckResult], None] | None = None,
) -> list[CheckResult]:
    """依次执行自检；``listener`` 用于 GUI 实时刷新。"""
    results: list[CheckResult] = []
    model_dir = config.resolved_model_dir()

    def add(result: CheckResult) -> None:
        results.append(result)
        if listener is not None:
            listener(result)

    add(_check_ffmpeg())
    add(_check_python())
    torch_result, _info = _check_torch(config)
    add(torch_result)
    add(_check_engine_deps(config))
    add(_check_aligner_deps(config))

    try:
        engine_spec = registry.get_spec(config.engine_id)
        add(
            _check_model(
                check_id="model_engine",
                title=tr("模型权重：{display_name}", display_name=engine_spec.localized_name),
                repo_id=engine_spec.model_id,
                model_dir=model_dir,
                deep=deep_models,
                progress=None,
            )
        )
    except Exception as exc:
        add(CheckResult("model_engine", tr("模型权重"), STATUS_WARN, tr("无法解析引擎：{exc}", exc=exc)))

    if config.srt_enabled:
        try:
            if not registry.capabilities_for(config.engine_id).native_timestamps:
                spec = get_role_spec(ALIGNER, "qwen3-forced-aligner")
                add(
                    _check_model(
                        check_id="model_aligner",
                        title=tr("模型权重：{display_name}", display_name=spec.localized_name),
                        repo_id=spec.model_id,
                        model_dir=model_dir,
                        deep=deep_models,
                        progress=None,
                    )
                )
        except Exception as exc:  # pragma: no cover
            log.debug("跳过对齐模型检查：%s", exc)

    add(_check_output_dir(config))
    add(_check_gui())
    return results


def repair(action: str, config: AppConfig, progress: ProgressFn | None = None) -> RepairResult:
    """执行一键修复动作；返回结果由 GUI 展示。"""
    log.info("执行修复动作：%s", action)
    model_dir = config.resolved_model_dir()

    if action.startswith("install_"):
        extra = action.removeprefix("install_")
        if extra == "ffmpeg":
            return _repair_ffmpeg(progress)

        def on_output(line: str) -> None:
            log.debug("[deps] %s", line)
            if progress:
                progress("install", 0.5, line[-160:])

        result = deps.install_extra(extra, on_output=on_output)
        if result.ok:
            return RepairResult(True, tr("extras[{extra}] 安装完成", extra=extra))
        return RepairResult(
            False,
            tr("安装 extras[{extra}] 失败：{error}\n{arg}", extra=extra, error=result.error, arg=result.output_tail[-600:]),
        )

    if action == "download_models":
        try:
            engine_spec = registry.get_spec(config.engine_id)
            repos = [engine_spec.model_id]
            if config.srt_enabled and not registry.capabilities_for(config.engine_id).native_timestamps:
                repos.append(get_role_spec(ALIGNER, "qwen3-forced-aligner").model_id)

            for repo in repos:
                message = tr("校验/下载 {repo}", repo=repo)

                def on_model_progress(fraction: float, text: str, repo: str = repo) -> None:
                    if progress:
                        progress("download", fraction, f"{repo} · {text}")

                model_store.ensure_model(repo, model_dir, progress=on_model_progress)
                if progress:
                    progress("download", 1.0, message)
            return RepairResult(True, tr("模型已就绪"))
        except Exception as exc:
            return RepairResult(False, tr("模型下载失败：{exc}\n{arg}", exc=exc, arg=getattr(exc, 'detail', '')))

    if action == "create_output_dir":
        try:
            paths.ensure_dir(config.resolved_output_dir())
            return RepairResult(True, tr("已创建：{arg}", arg=config.resolved_output_dir()))
        except Exception as exc:
            return RepairResult(False, tr("创建失败：{exc}", exc=exc))

    if action in ("recheck", "recheck_cuda"):
        return RepairResult(True, tr("重新检测完成"))

    return RepairResult(False, tr("未知修复动作：{action}", action=action))


def _repair_ffmpeg(progress: ProgressFn | None) -> RepairResult:
    """尝试用 winget 静默安装 ffmpeg；失败时给出下载指引。"""
    winget = shutil.which("winget")
    if not winget:
        return RepairResult(
            False,
            "未找到 winget，无法自动安装 ffmpeg。\n"
            "请下载 https://www.gyan.dev/ffmpeg/builds/ 解压后把 bin 目录加入 PATH，然后重新检测。",
        )
    if progress:
        progress("install", 0.2, tr("正在通过 winget 安装 ffmpeg…"))
    try:
        completed = subprocess.run(
            [
                winget,
                "install",
                "--id",
                "Gyan.FFmpeg",
                "-e",
                "--source",
                "winget",
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            capture_output=True,
            text=True,
            timeout=900,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        return RepairResult(False, tr("winget 执行失败：{exc}", exc=exc))
    if completed.returncode != 0:
        return RepairResult(
            False,
            tr("自动安装失败，请手动安装 ffmpeg 并加入 PATH。\n") + (completed.stdout or "")[-500:],
        )
    from asr_transcriber.pipeline import decode

    try:
        decode.find_ffmpeg()
    except Exception:
        return RepairResult(False, tr("安装完成但 PATH 尚未生效，请重启本程序后再检测。"))
    return RepairResult(True, tr("ffmpeg 安装成功"))


def summary(results: list[CheckResult]) -> str:
    """把自检结果压缩成一句话，用于状态栏。"""
    failed = [r for r in results if r.status == STATUS_FAIL]
    warned = [r for r in results if r.status == STATUS_WARN]
    if failed:
        return tr("{arg} 项需要修复，{arg2} 项提醒", arg=len(failed), arg2=len(warned))
    if warned:
        return tr("环境可用（{arg} 项提醒）", arg=len(warned))
    return tr("环境检查全部通过")


def _first_line(command: list[str]) -> str:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        return (completed.stdout or completed.stderr or "").splitlines()[0].strip()
    except Exception:
        return tr("版本未知")
