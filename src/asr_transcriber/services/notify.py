"""Windows 系统通知：优先用系统 Toast，失败则静默降级（GUI 内仍会提示）。"""

from __future__ import annotations

import base64
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_TOAST_SCRIPT = r"""
param([string]$Title, [string]$Message)
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
    [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$texts = $template.GetElementsByTagName("text")
$texts.Item(0).AppendChild($template.CreateTextNode($Title)) | Out-Null
$texts.Item(1).AppendChild($template.CreateTextNode($Message)) | Out-Null
$toast = [Windows.UI.Notifications.ToastNotification]::new($template)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("Microsoft.PowerShell").Show($toast)
"""


def notify(title: str, message: str, *, enabled: bool = True, blocking: bool = False) -> bool:
    """弹出 Windows 通知；返回是否成功发起。"""
    if not enabled or os.name != "nt":
        return False
    if blocking:
        return _show_toast(title, message)
    threading.Thread(
        target=_show_toast,
        args=(title, message),
        name="toast",
        daemon=True,
    ).start()
    return True


def _show_toast(title: str, message: str) -> bool:
    script_path: Path | None = None
    try:
        fd, name = tempfile.mkstemp(prefix="asr-toast-", suffix=".ps1")
        script_path = Path(name)
        # PowerShell 脚本用 UTF-8 BOM 保存，避免中文乱码
        payload = _TOAST_SCRIPT.encode("utf-8")
        with os.fdopen(fd, "wb") as handle:
            handle.write(b"\xef\xbb\xbf" + payload)

        encoded = base64.b64encode(
            f"& '{script_path}' -Title '{_escape(title)}' -Message '{_escape(message)}'".encode("utf-16-le")
        ).decode("ascii")
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0:
            log.debug("Toast 失败：%s", (completed.stderr or "").strip()[:300])
            return False
        return True
    except Exception as exc:  # pragma: no cover - 取决于系统策略
        log.debug("Toast 异常：%s", exc)
        return False
    finally:
        if script_path is not None:
            try:
                script_path.unlink(missing_ok=True)
            except OSError:
                pass


def _escape(value: str) -> str:
    return value.replace("'", "''").replace("\r", " ").replace("\n", " ")[:200]


def beep() -> None:
    """完成提示音（Windows 用 winsound，其他平台忽略）。"""
    try:
        import winsound

        winsound.MessageBeep()
    except Exception:  # pragma: no cover
        pass
