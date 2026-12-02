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


def auto_rename_path(path: Path) -> Path:
    """重名时按「名称（1）.txt」生成新的可用路径（全角括号，符合中文习惯）。

    只生成名字，不移动文件；调用方决定是否采用。
    """
    parent = path.parent
    suffix = path.suffix
    stem = path.stem
    candidate = path
    index = 1
    while candidate.exists():
        candidate = parent / f"{stem}（{index}）{suffix}"
        index += 1
    return candidate


def _same_file(a: Path, b: Path) -> bool:
    """Windows 下大小写不敏感，用 normcase 判断是否同一个文件。"""
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


def rename_output(
    txt_path: Path,
    srt_path: Path | None,
    new_name: str,
) -> tuple[Path, Path | None]:
    """把输出文件改名到 ``new_name``（含扩展名），返回新的 (txt, srt) 路径。

    - 目标已存在时抛 :class:`AsrTranscriberError`（调用方必须先确认，绝不覆盖）；
    - 仅大小写不同（Windows 常见）时用临时名中转，保证改名成功；
    - srt 跟随 txt 的新主名一起改名，保持成对。
    """
    target = txt_path.parent / new_name
    if not _same_file(txt_path, target) and target.exists():
        raise AsrTranscriberError(f"已存在同名文件：{target.name}")
    if not txt_path.exists():
        raise AsrTranscriberError(f"输出文件不存在：{txt_path.name}")

    if _same_file(txt_path, target) and txt_path.name != target.name:
        temp = txt_path.with_name(txt_path.name + ".renaming")
        txt_path.rename(temp)
        temp.rename(target)
    elif txt_path.name != target.name:
        txt_path.rename(target)

    new_srt: Path | None = None
    if srt_path is not None and srt_path.exists():
        desired = srt_path.parent / f"{target.stem}{srt_path.suffix}"
        if desired.name != srt_path.name:
            if desired.exists() and not _same_file(desired, srt_path):
                # srt 与 txt 成对；若目标名被占用，用自动编号避免覆盖
                desired = auto_rename_path(desired)
            if _same_file(srt_path, desired) and srt_path.name != desired.name:
                temp = srt_path.with_name(srt_path.name + ".renaming")
                srt_path.rename(temp)
                temp.rename(desired)
            else:
                srt_path.rename(desired)
        new_srt = desired
    return target, new_srt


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
