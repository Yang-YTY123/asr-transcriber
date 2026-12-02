"""日志：写入用户目录日志文件，并把日志广播给 GUI 日志查看器。"""

from __future__ import annotations

import collections
import logging
import logging.handlers
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from asr_transcriber.core import paths

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_CONFIGURED = False


class LogBus:
    """内存环形缓冲 + 订阅者分发，供 GUI 实时查看日志。

    Python 的 logging 回调可能在任意线程触发，订阅方需自行切回 GUI 线程
    （本项目通过 Qt signal 完成）。
    """

    def __init__(self, capacity: int = 2000) -> None:
        self._buffer: collections.deque[str] = collections.deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._subscribers: list[Callable[[str], None]] = []

    def append(self, line: str) -> None:
        with self._lock:
            self._buffer.append(line)
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(line)
            except Exception:  # pragma: no cover - 订阅者异常不应影响日志
                pass

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._buffer)

    def subscribe(self, callback: Callable[[str], None]) -> None:
        with self._lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[str], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)


LOG_BUS = LogBus()


class _BusHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            LOG_BUS.append(self.format(record))
        except Exception:  # pragma: no cover
            pass


def log_file_path() -> Path:
    return paths.log_dir() / "asr-transcriber.log"


def setup_logging(level: int | str = logging.INFO, *, console: bool = True) -> Path:
    """初始化根日志；重复调用是幂等的，返回日志文件路径。"""
    global _CONFIGURED
    log_path = log_file_path()
    if _CONFIGURED:
        return log_path

    paths.ensure_dir(log_path.parent)
    root = logging.getLogger()
    root.setLevel(level)

    formatter = logging.Formatter(_LOG_FORMAT, _DATE_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=5 * 1024 * 1024, backupCount=4, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    bus_handler = _BusHandler()
    bus_handler.setFormatter(formatter)
    root.addHandler(bus_handler)

    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(formatter)
        root.addHandler(stream)

    # 第三方库降噪
    for noisy in ("urllib3", "httpx", "httpcore", "filelock", "matplotlib"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _CONFIGURED = True
    logging.getLogger(__name__).info("日志已初始化：%s", log_path)
    return log_path


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def reset_logging_for_tests() -> None:
    """测试辅助：允许在临时目录重新初始化日志。"""
    global _CONFIGURED
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # pragma: no cover
            pass
    _CONFIGURED = False
