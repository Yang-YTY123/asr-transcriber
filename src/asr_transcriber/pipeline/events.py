"""管道进度事件：GUI、CLI 共用同一套回调契约。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

#: 阶段标识（与进度区间绑定）
STAGE_EXTRACT = "extract"
STAGE_INFER = "infer"
STAGE_ALIGN = "align"
STAGE_WRITE = "write"

STAGE_LABELS = {
    STAGE_EXTRACT: "抽取音轨",
    STAGE_INFER: "语音识别",
    STAGE_ALIGN: "时间轴对齐",
    STAGE_WRITE: "写入文件",
}


@dataclass(frozen=True)
class ProgressEvent:
    """一次进度更新。

    Attributes:
        stage: ``extract`` / ``infer`` / ``align`` / ``write``。
        fraction: 整体进度 0~1（已按阶段加权）。
        processed_seconds: 已处理的音频秒数（真实物理量）。
        total_seconds: 音频总秒数。
        message: 供状态栏展示的短文本。
    """

    stage: str
    fraction: float
    processed_seconds: float = 0.0
    total_seconds: float = 0.0
    message: str = ""

    @property
    def stage_label(self) -> str:
        return STAGE_LABELS.get(self.stage, self.stage)


ProgressCallback = Callable[[ProgressEvent], None]
