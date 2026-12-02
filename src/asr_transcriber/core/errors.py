"""异常类型：GUI 依据异常类型决定提示与"一键修复"动作。"""

from __future__ import annotations


class AsrTranscriberError(Exception):
    """所有业务异常基类。"""

    user_message = "发生未知错误"

    def __init__(self, message: str = "", *, detail: str | None = None) -> None:
        super().__init__(message or self.user_message)
        self.detail = detail
        self.user_message = message or self.user_message


class DependencyMissingError(AsrTranscriberError):
    """缺少某个引擎/角色所需的 Python 包（可用 extras 一键补装）。"""

    def __init__(
        self,
        engine_id: str,
        extra: str,
        modules: list[str],
        *,
        message: str | None = None,
        detail: str | None = None,
    ) -> None:
        self.engine_id = engine_id
        self.extra = extra
        self.modules = modules
        super().__init__(
            message
            or f"引擎 {engine_id} 缺少依赖：{', '.join(modules)}。可一键安装 extras[{extra}]。",
            detail=detail,
        )


class EngineLoadError(AsrTranscriberError):
    """模型加载失败（权重损坏、显存不足、CUDA 不兼容等）。"""

    user_message = "引擎加载失败"


class AudioDecodeError(AsrTranscriberError):
    """ffmpeg/ffprobe 解码失败。"""

    user_message = "音频解码失败"


class ModelIntegrityError(AsrTranscriberError):
    """模型权重校验失败且无法自动修复。"""

    user_message = "模型权重校验失败"


class AlignmentError(AsrTranscriberError):
    """对齐阶段失败（通常是文本与音频不匹配）。"""

    user_message = "时间轴对齐失败"


class TaskCancelled(AsrTranscriberError):
    """用户取消任务。"""

    user_message = "任务已取消"


class FFmpegNotFoundError(AudioDecodeError):
    """系统 PATH 中找不到 ffmpeg/ffprobe。"""

    user_message = "未找到 ffmpeg"
