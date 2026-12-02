# 架构说明

这份文档解释 ASR Transcriber 为什么这样分层，以及扩展时应该改哪里。目标只有一个：
**模型会不断更新，框架不应该跟着改。**

## 设计红线

1. 管道阶段与模型无关。抽轨、VAD 切块、识别、对齐、清洗、写盘各自是独立模块，可以单独替换。
2. 适配器只写"家族"，不写"型号"。`engines/qwen3.py` 覆盖 Qwen3-ASR 全家族，`engines/faster_whisper.py`
   覆盖 Whisper turbo/large-v3 全系。新增同族模型只是配置。
3. GUI 与管道只依赖两个接口：`capabilities()` 和 `transcribe(audio, lang)`。UI 状态（时间戳开关是否可用、
   是否自动启用对齐、切片上限）全部由 capabilities 推导。
4. 辅助模型按角色注册。对齐器、说话人分离、标点模型都是"角色 + 适配器"，不与具体 ASR 引擎绑定。
5. 依赖按引擎家族声明为 extras，缺依赖时自动检测并提示一键补装，用户不需要手写 pip。

## 模块地图

```
src/asr_transcriber/
├── core/          配置、路径、设备探测、日志、数据模型（TaskRecord/TranscriptResult/…）
├── engines/       AsrEngine 接口、家族适配器（qwen3 / faster_whisper）、注册表与引擎管理器
├── roles/         角色接口（AlignerProtocol 等）与角色注册表
├── aligners/      qwen3_forced.py：Qwen3-ForcedAligner 适配器
├── pipeline/      decode / vad / recognize / align / cleanup / writers / runner
├── services/      模型下载校验、依赖安装、历史、输出、队列、通知、自检
├── gui/           PySide6 + qfluentwidgets 主窗口、任务列表、预览、历史侧栏、自检对话框
├── cli.py         python -m asr_transcriber 命令行入口
└── app.py         GUI 启动入口
```

依赖方向是单向的：`gui → services/pipeline → engines/roles → core`。`core` 不 import torch，也不 import Qt。

## 数据契约

```python
EngineCapabilities(
    engine_id, display_name, family,
    native_timestamps, supported_languages, max_audio_seconds,
    supports_word_timestamps, is_gpu_accelerated, notes,
    preferred_chunk_seconds,          # 为进度反馈建议的切片长度
)

AsrEngine.transcribe(audio: AudioClip, lang: str | None, *,
                     want_timestamps: bool, progress: EngineProgressFn) -> Segment | list[Segment]

AlignerProtocol.align(audio: AudioClip, text: str, language: str) -> list[Word]
```

`Segment` / `Word` 只承载文本与秒级时间，任何引擎的原始返回都要先归一成它们，管道之后不再关心模型。

## 管道执行

`pipeline/runner.py` 的 `TranscriptionPipeline.run()`：

1. `probe()` 读取时长、流信息（ffprobe）。
2. `extract_audio()` 抽 16 kHz mono wav（ffmpeg `-progress pipe:1`），进度 0–5%。
3. 规划切片：`limit = min(max_audio_seconds, preferred_chunk_seconds)`。音频没超过上限就不做 VAD；
   超过才用 silero-vad 在静音点切，并保证覆盖全时长、尾块合并。
4. `recognize()` 逐块调用引擎；每块内部把引擎的段级回调折算成"已处理秒数"，进度 5–90%。
5. `align()`：引擎有原生时间戳就直接用；否则调用 `aligner` 角色给全文打轴，90–95%。
6. `cleanup()`：NFKC、去零宽字符、中文标点恢复、去重复短语/标点。
7. `writers`：按标点/长度/时长切 SRT cue，写 txt（UTF-8-SIG，Windows 记事本友好）与 srt，95–100%。

进度是"真实物理量"：已处理音频秒数 / 总秒数，不再乘一个假系数。

## 为什么是 30 秒切片

- Qwen3-ASR 单次可吃 240 秒，但一次推理期间没有中间信号，3 分钟音频会整段"卡住"。
- 12 秒切片进度最密，但实测 CER 从 1.58% 升到 2.53%，且块边界会出现重复字。
- 30 秒在 3 分钟音频上切 9 块，进度每 4–12 秒前进一次，准确率与 12 秒切片相比反而更好。

切片长度由适配器通过 `preferred_chunk_seconds` 声明，属于引擎能力，不属于框架硬编码。

## 角色注册

角色是一类"辅助模型"的插槽，目前有 `aligner`，预留 `diarizer`、`punctuator`：

```python
@dataclass(frozen=True)
class RoleSpec:
    role: str
    role_id: str
    display_name: str
    factory: Callable[[RoleContext], object]
    extra: str | None
    required_modules: tuple[str, ...]
    description: str
    model_id: str | None = None
```

`roles.registry.resolve_aligner("auto")` 会选择第一个依赖齐全的对齐器。对齐器只接收"音频 + 文本"，
不 import 任何 ASR 适配器，这是它能跨引擎复用的原因。

## 扩展引擎

### 同家族（零代码）

编辑 `%APPDATA%\asr-transcriber\engines.local.json`：

```json
{
  "engines": [
    {"engine_id": "qwen3-asr-0.6b", "adapter": "qwen3", "model_id": "Qwen/Qwen3-ASR-0.6B",
     "display_name": "Qwen3-ASR-0.6B（轻量）", "extra": "qwen"}
  ]
}
```

注册表启动时合并这些条目，GUI 下拉框自动出现。

### 新家族（只写适配器）

```python
class MyEngine(AsrEngine):
    family = "myfamily"
    extra = "myextra"
    required_modules = ("mylib", "torch")

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine_id=self.spec.engine_id,
            display_name=self.spec.display_name,
            family=self.family,
            native_timestamps=False,
            supported_languages=("zh", "en"),
            max_audio_seconds=120.0,
            preferred_chunk_seconds=30.0,
        )

    def transcribe(self, audio, lang=None, *, want_timestamps=False, progress=None):
        model = self._ensure_loaded()
        text = model(audio.path)
        if progress:
            progress(audio.duration, "转录中")
        return Segment(text=text)

register_adapter("myfamily", MyEngine)
register_spec(EngineSpec(..., adapter="myfamily", model_id="org/model", extra="myextra"))
```

在 `pyproject.toml` 增加 `[project.optional-dependencies] myextra = [...]`，`services/deps.py` 会据此生成
安装命令，GUI 的"补装依赖"按钮即可工作。

## GUI 并发模型

- 队列只有一个工作线程（`services/queue.py`），按顺序执行任务；GUI 线程永不阻塞。
- 工作线程通过 Qt 信号（`gui/bridge.py`）把任务状态、进度、完成/失败事件发回主线程。
- 每个任务记录 `queued_at / started_at / finished_at / processed_seconds`，界面显示真实耗时与排队时间。
- 关闭窗口时先确认，再停止队列、释放引擎和显存。

## 测试策略

- `tests/test_pipeline_e2e.py` 用假的引擎/对齐器跑完整管道（含 mp4 抽轨、切片、SRT），不需要 GPU。
- `tests/test_engines.py` 在子进程里断言 `import engines` 不会加载 torch，保证注册表的轻量。
- `tests/test_output_rename.py` 覆盖输出改名、自动编号、大小写、拒绝覆盖。
- 真实模型自测用 `scripts/selftest_e2e.py`（CER、关键内容、SRT 校验）与
  `scripts/capture_progress_frames.py`（3 分钟视频的进度取证）。

## 关键取舍

| 决定 | 原因 |
|---|---|
| Qwen3-ASR 设为默认 | 中文与中英混说的准确率优先于生态成熟度 |
| 对齐器独立角色 | 换 ASR 不用换对齐器，换对齐器也不用改 ASR |
| txt 用 UTF-8-SIG | Windows 记事本/Excel 打开不乱码 |
| 输出与历史分离 | 用户删了输出文件，历史快照仍能重新导出 |
| 引擎按 extras 分包 | 只装需要的家族，避免把所有模型依赖塞进基础安装 |
| 切片长度写在 capabilities | 不同引擎的吞吐与上限不同，框架不做统一假设 |
