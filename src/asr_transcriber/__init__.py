"""asr-transcriber：桌面音视频转写工具。

角色管道 + 引擎家族适配器架构：
- ``asr_transcriber.pipeline``  ：与模型无关的处理阶段
- ``asr_transcriber.engines``   ：ASR 引擎家族适配器
- ``asr_transcriber.aligners``  ：辅助模型（对齐）角色适配器
- ``asr_transcriber.gui``       ：PySide6 + qfluentwidgets 桌面界面
"""

__version__ = "0.1.1"
APP_NAME = "asr-transcriber"
APP_DISPLAY_NAME = "ASR Transcriber"
