"""Qt 信号桥：把后台线程回调安全地切回 GUI 线程。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class WorkerBridge(QObject):
    """worker 线程只 emit 信号，由 Qt 的队列连接切回主线程。"""

    taskChanged = Signal(object)
    taskProgress = Signal(object, object)
    taskMessage = Signal(object, str)
    taskCompleted = Signal(object)
    taskFailed = Signal(object)
    queueIdle = Signal()
    deviceReady = Signal(object)

    logLine = Signal(str)
    toast = Signal(str, str)

    checkUpdated = Signal(object)
    checksFinished = Signal(object)
    repairFinished = Signal(object)
    installOutput = Signal(str)
