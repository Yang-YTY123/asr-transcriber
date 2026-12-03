"""界面语言资源：中文为源文案，英文为翻译表。

设计要点：

- **单一文案源**：代码里只写中文原文，英文通过 ``locales/en.json`` 查表，
  避免"中英两份界面代码"各自维护。
- **兜底**：英文缺 key 时原样返回中文（不会空白/崩溃），同时记一条 warning，
  方便开发阶段用 ``scripts/check_i18n.py`` 扫出漏配。
- **持久化**：语言代码由 :class:`~asr_transcriber.core.config.AppConfig` 保存；
  首次运行由 :func:`apply_language` 根据系统语言决定，之后沿用用户选择。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

LANGUAGES = ("zh", "en")
DEFAULT_LANGUAGE = "zh"

_current = DEFAULT_LANGUAGE
_warned: set[str] = set()

#: 英文翻译表的资源文件（key 是代码里的中文原文，value 是英文模板）。
#: 放在 JSON 里而不是写死在代码中，便于审校、增量维护与漏配检查。
_LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"


def _load_catalog() -> dict[str, str]:
    """读取 ``locales/en.json``；缺失或损坏时返回空表（界面退回中文，不崩溃）。"""
    path = _LOCALES_DIR / "en.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("无法加载语言资源 %s：%s", path, exc)
        return {}
    if not isinstance(payload, dict):
        log.warning("语言资源格式不正确：%s", path)
        return {}
    return {str(key): str(value) for key, value in payload.items()}


CATALOG: dict[str, str] = _load_catalog()


def normalize_language(code: str | None) -> str:
    """把任意语言代码归一到 ``zh`` / ``en``；无法识别时返回空串。"""
    value = (code or "").strip().lower().replace("_", "-")
    if not value:
        return ""
    if value.startswith("zh"):
        return "zh"
    if value.startswith("en"):
        return "en"
    return ""


def detect_system_language() -> str:
    """读取 Windows 系统显示语言：简体/繁体中文都归为 ``zh``，其余归 ``en``。"""
    try:  # Qt 的 uiLanguages() 返回按优先级排序的 BCP-47 列表
        from PySide6.QtCore import QLocale

        for code in QLocale.system().uiLanguages():
            language = normalize_language(code)
            if language:
                return language
    except Exception:
        pass
    try:
        import ctypes

        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        primary = langid & 0x3FF
        return "zh" if primary == 0x04 else "en"
    except Exception:
        return DEFAULT_LANGUAGE


def language() -> str:
    """当前界面语言。"""
    return _current


def is_english() -> bool:
    return _current == "en"


def set_language(code: str) -> str:
    """切换界面语言；非法值回退到默认中文。"""
    global _current
    language_code = normalize_language(code) or DEFAULT_LANGUAGE
    if language_code != _current:
        log.info("界面语言切换为 %s", language_code)
    _current = language_code
    return _current


def apply_language(config: object) -> bool:
    """按配置决定界面语言；返回是否写入了首启检测结果。

    配置里没有合法语言时视为首次启动：检测系统语言并写回配置（由调用方保存）。
    环境变量 ``ASR_TRANSCRIBER_UI_LANG`` 可强制指定，供测试/排障使用。
    """
    import os

    forced = normalize_language(os.environ.get("ASR_TRANSCRIBER_UI_LANG"))
    stored = normalize_language(getattr(config, "ui_language", "") or "")
    changed = False
    if forced:
        selected = forced
    elif stored:
        selected = stored
    else:
        selected = detect_system_language()
        try:
            config.ui_language = selected  # type: ignore[attr-defined]
        except Exception:
            pass
        changed = True
    set_language(selected)
    return changed


def target_language_label() -> str:
    """切换按钮上的文字：始终显示“目标语言”。"""
    return "切换为中文" if _current == "en" else "Switch to English"


def _has_cjk(text: str) -> bool:
    return any("\u3400" <= char <= "\u9fff" for char in text)


def tr(text: str, **kwargs: object) -> str:
    """把中文原文翻译成当前界面语言；英文缺 key 时原样返回并记录 warning。"""
    if _current == "zh":
        template = text
    else:
        template = CATALOG.get(text)
        if template is None:
            # 纯 ASCII（型号名、文件格式等）不需要翻译，也不该刷 warning。
            if _has_cjk(text) and text not in _warned:
                _warned.add(text)
                log.warning("缺少英文文案，回退中文：%s", text)
            template = text
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError) as exc:
        log.warning("文案占位符不匹配：%s（%s）", template, exc)
        return template


def reset_for_tests() -> None:
    """测试用：恢复默认语言并清空 warning 记录。"""
    global _current
    _current = DEFAULT_LANGUAGE
    _warned.clear()

