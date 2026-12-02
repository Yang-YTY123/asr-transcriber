"""服务层：队列、历史、输出、依赖、自检等应用级能力。

为避免包初始化期的循环导入，这里不集中 re-export；使用方直接
``from asr_transcriber.services.history import HistoryStore`` 等。
"""
