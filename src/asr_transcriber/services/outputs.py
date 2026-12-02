"""输出文件管理：命名、去重、写入、打开。"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from asr_transcriber.core.errors import AsrTranscriberError
from asr_transcriber.pipeline.writers import write_srt, write_txt

if TYPE_CHECKING:
    from collections.abc import Sequence

    from asr_transcriber.pipeline.writers import Cue

log = logging.getLogger(__name__)

_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_stem(name: str) -> str:
    """把任意输入文件名主名转成安全的输出主名。"""
    stem = _INVALID_NAME.sub("_", name).strip().strip(".")
    return stem or "transcript"


def unique_output_path(directory: Path, stem: str, suffix: str) -> Path:
    """若同名文件已存在，自动追加 ``(1)``、``(2)``。"""
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{suffix}"
    index = 1
    while candidate.exists():
        candidate = directory / f"{stem} ({index}){suffix}"
        index += 1
    return candidate


def write_outputs(
    output_dir: Path,
    source_stem: str,
    text: str,
    cues: Sequence[Cue],
    *,
    want_srt: bool,
) -> tuple[Path, Path | None]:
    """写 txt（必选）与 srt（可选），返回路径。"""
    stem = safe_stem(source_stem)
    txt_path = unique_output_path(output_dir, stem, ".txt")
    write_txt(txt_path, text)

    srt_path: Path | None = None
    if want_srt and cues:
        srt_path = unique_output_path(output_dir, stem, ".srt")
        write_srt(srt_path, list(cues))
    return txt_path, srt_path


def open_file(path: Path) -> None:
    """用系统默认程序打开文件。"""
    if not path.exists():
        raise AsrTranscriberError(f"文件不存在：{path}")
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:  # pragma: no cover - 非目标平台
        subprocess.Popen(["xdg-open", str(path)])


def reveal_in_explorer(path: Path) -> None:
    """在资源管理器中定位文件（文件不存在时打开其父目录）。"""
    if os.name == "nt":
        if path.exists():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            parent = path.parent if path.parent.exists() else Path.home()
            subprocess.Popen(["explorer", str(parent)])
    else:  # pragma: no cover
        subprocess.Popen(["xdg-open", str(path.parent if path.suffix else path)])


def reexport(entry_paths: dict[str, str | None], text: str, render_cues: Sequence[Cue]) -> dict[str, str]:
    """从历史快照重新导出 txt/srt（输出文件被挪走/删除时使用）。"""
    result: dict[str, str] = {}
    txt_value = entry_paths.get("txt")
    if txt_value:
        target = Path(txt_value)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_txt(target, text)
        result["txt"] = str(target)
    srt_value = entry_paths.get("srt")
    if srt_value and render_cues:
        target = Path(srt_value)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_srt(target, list(render_cues))
        result["srt"] = str(target)
    return result
