"""输出文件改名语义测试：成对改名、大小写、重名禁止覆盖、自动编号。"""

from __future__ import annotations

from pathlib import Path

import pytest

from asr_transcriber.core.errors import AsrTranscriberError
from asr_transcriber.services import outputs

FAKE_SRT = "1\n00:00:00,000 --> 00:00:01,000\n你好\n"


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_rename_output_renames_txt_and_following_srt(tmp_path: Path) -> None:
    txt = _write(tmp_path / "旧名字.txt", "转写正文")
    srt = _write(tmp_path / "旧名字.srt", FAKE_SRT)

    new_txt, new_srt = outputs.rename_output(txt, srt, "会议纪要-2026-12-02.txt")

    assert new_txt == tmp_path / "会议纪要-2026-12-02.txt"
    assert new_txt.exists() and new_txt.read_text(encoding="utf-8") == "转写正文"
    assert new_srt == tmp_path / "会议纪要-2026-12-02.srt"
    assert new_srt is not None and new_srt.exists()
    assert not txt.exists() and not srt.exists()


def test_rename_output_without_srt(tmp_path: Path) -> None:
    txt = _write(tmp_path / "a.txt", "x")
    new_txt, new_srt = outputs.rename_output(txt, None, "b.txt")
    assert new_txt == tmp_path / "b.txt"
    assert new_srt is None


def test_rename_output_refuses_to_overwrite(tmp_path: Path) -> None:
    txt = _write(tmp_path / "旧.txt", "旧内容")
    _write(tmp_path / "新.txt", "别人的内容")

    with pytest.raises(AsrTranscriberError):
        outputs.rename_output(txt, None, "新.txt")

    assert txt.exists() and txt.read_text(encoding="utf-8") == "旧内容"
    assert (tmp_path / "新.txt").read_text(encoding="utf-8") == "别人的内容"


def test_rename_output_case_only_change(tmp_path: Path) -> None:
    txt = _write(tmp_path / "Meeting.txt", "x")
    new_txt, _ = outputs.rename_output(txt, None, "MEETING.txt")
    assert new_txt.name == "MEETING.txt"
    assert new_txt.exists()


def test_auto_rename_path_uses_fullwidth_counter(tmp_path: Path) -> None:
    first = tmp_path / "会议.txt"
    _write(first, "x")
    second = outputs.auto_rename_path(first)
    assert second.name == "会议（1）.txt"
    _write(second, "x")
    third = outputs.auto_rename_path(first)
    assert third.name == "会议（2）.txt"


def test_rename_output_srt_conflict_uses_auto_name(tmp_path: Path) -> None:
    txt = _write(tmp_path / "a.txt", "x")
    srt = _write(tmp_path / "a.srt", FAKE_SRT)
    _write(tmp_path / "b.srt", "已存在的字幕")

    new_txt, new_srt = outputs.rename_output(txt, srt, "b.txt")

    assert new_txt.name == "b.txt"
    assert new_srt is not None and new_srt.name == "b（1）.srt", "字幕冲突时不能覆盖"
    assert (tmp_path / "b.srt").read_text(encoding="utf-8") == "已存在的字幕"


def test_rename_output_missing_source(tmp_path: Path) -> None:
    with pytest.raises(AsrTranscriberError):
        outputs.rename_output(tmp_path / "不存在.txt", None, "新.txt")
