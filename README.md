[English](README.en.md) | **简体中文**

# ASR Transcriber

**把音视频拖进来，剩下的交给它。** 一款 Windows 桌面端的本地语音转文字工具：会议录音、访谈视频
拖进窗口就能转成可编辑文本和字幕（`srt`），支持中英日与中英混说，全程离线，模型可换、框架不改。

**项目主页：** <https://yang-yty123.github.io/asr-transcriber/>

> **下载包只有约 1 MB，不是没打包完。** Release 里的压缩包只含源码和启动脚本，体积小、下载快，
> 网络不好也能先拿到。Python 环境、PyTorch 与模型权重都不在包内：首次双击启动时会自动检测并
> 安装依赖、下载模型（约 9 GB，仅第一次），全程不需要命令行。

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/badge/release-v0.1.1-2ea44f.svg)](../../releases)
[![Python](https://img.shields.io/badge/python-3.12-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D4.svg)](#系统要求与限制)

![演示：拖入视频 → 真实进度推进 → 字幕预览（2 倍速）](docs/screenshots/demo.gif)

| 中文界面 | English UI |
| --- | --- |
| ![主界面：拖拽区、任务列表、转录预览、历史侧栏](docs/screenshots/main-window.png) | ![English UI: drop zone, task list, preview pane, history sidebar](docs/screenshots/main-window-en.png) |

![转录中的任务行：真实"已处理 / 总时长"与分阶段进度](docs/screenshots/transcribing.png)

## 这是什么

ASR Transcriber 是一个"傻瓜化"的离线语音转文字桌面应用：把会议录音、访谈视频
`mp4 / mkv / mov / avi / mp3 / wav / m4a / flac / aac / ogg`
直接拖进窗口，它会自动抽音轨、切块、识别、对齐时间轴，把语音转写成可编辑的文本和 SRT 字幕，
写到你选定的目录，并在软件里保留可预览、可重新导出的历史记录。不需要命令行、不需要自己装环境、
不需要把音频上传到任何服务器。

它解决三个具体问题：

- **中文与中英混说的准确率**：默认引擎是 Qwen3-ASR-1.7B，中文、英文、日语以及"开会时中英夹杂"的场景
  表现明显好于通用 Whisper 方案；识别的数字、日期、金额、电话号码会按口语习惯写成中文数字。
- **模型迭代不再重写框架**：管道、GUI、进度、历史、SRT 全部与模型无关，换引擎只改一行配置；
  新模型只要属于已支持的家族，零代码接入。
- **把"装环境"这件事从用户手里拿走**：双击启动脚本后自动下载 uv、准备独立的 Python 3.12、
  下载便携 ffmpeg 与 PyTorch、安装依赖并打开界面——系统里不需要预先装任何运行时，全程不用命令行。
  首次自检向导把 ffmpeg、CUDA、权重完整性逐项检查并给出一键修复。

## 如果你正在寻找……

如果下面这几句话看着眼熟，这个项目大概率能帮上忙：

- 在找离线语音转文字工具，最好不用把录音上传到网上？
- 想让视频自动出字幕，又不想先学 ffmpeg 和命令行？
- 有一段中英混说的会议录音，想直接拿到可编辑文本和 SRT？

## 核心特性

| | |
|---|---|
| **双击即用** | 不需要预装 Python、uv 或 ffmpeg：启动脚本自动下载全部环境并打开界面，只有第一次需要等待约 9 GB 下载（实测裸机约 6 分钟准备运行时，取决于网速） |
| **引擎无关的管道** | 抽轨 → VAD 切块 → 识别 → 对齐 → 清洗 → 写盘，每个阶段独立可替换；GUI 只依赖 `capabilities()` 与 `transcribe()` 两个接口 |
| **双引擎，一键切换** | 默认 Qwen3-ASR-1.7B（中文/中英混说实测 CER 1.58%），完整内置 faster-whisper large-v3-turbo / large-v3；想要准确率还是熟悉度，下拉框点一下 |
| **模型自由** | 四个预设一键换；列表之外的模型粘贴 Hugging Face 名称或选本地文件夹，即加即用；模型差异由适配层吸收，换模型零成本 |
| **中英日混说** | 一句里中英切换不会被强行翻译或丢弃，英文术语、API 名、人名保持原样 |
| **拖拽即用** | 多文件一次拖入，自动排队；视频自动抽音轨，音频/视频同一个入口 |
| **真实进度** | 显示"已处理 mm:ss / 总 mm:ss"，按 VAD 切片逐块推进；空窗期有脉动提示，不做假百分比 |
| **时间轴与 SRT** | Qwen3-ForcedAligner-0.6B 按角色注册，给任意文本打轴；SRT 按标点/长度/时长切分，可直接导入剪辑软件 |
| **历史与快照** | 历史记录保存全文与 SRT 快照，输出文件被移走/删除也能一键重新导出；支持重命名、删除记录、删除文件 |
| **一键自检** | 首次启动检查 ffmpeg、torch/CUDA、依赖、权重 sha256、输出目录，缺什么补什么 |
| **完全离线** | 转写不联网；只有首次准备环境与模型时需要联网（PyPI 镜像、hf-mirror），之后完全离线，日志、历史、输出都留在本机 |
| **中英双语界面** | 首次启动跟随 Windows 显示语言（中文系统→中文，其余→英文）；标题栏按钮随时切换，所有文案走同一份语言资源，漏配自动回退 |

如果这个项目帮到了你，点个 **Star** 让更多人看到它。

## 双击跑起来（第一次约 9 GB 下载）

1. **拿到代码**：`git clone https://github.com/Yang-YTY123/asr-transcriber.git`，或从
   [Releases](../../releases) 下载 `asr-transcriber-0.1.1-source.zip` 解压。
2. **双击启动**：双击 `启动 ASR Transcriber.bat`（或 `start.bat`）。脚本会自动完成全部环境准备：
   下载 uv（GitHub 直连失败会走镜像）→ 用 uv 准备独立 Python 3.12 → 下载 PyTorch CUDA 运行时 →
   安装其余依赖 → 下载便携 ffmpeg 并注入 PATH → 打开界面。全程无需命令行、无需预装 Python 或 ffmpeg。
3. **拖文件**：把音频或视频拖进窗口，等任务变绿，点一下就能预览、复制、打开文件或定位目录。

> 首次运行需要下载 PyTorch 与模型（合计约 9 GB，已默认走国内镜像）。这一步取决于网速，
> 之后转写完全离线；第二次启动会直接复用环境（通常几秒）。更细的安装、代理与排障说明见
> [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

## 系统要求与限制

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11 64 位（主力支持）；Linux/macOS 理论可跑，但未做发布验证 |
| Python | 无需预装：启动脚本会下载 uv，由 uv 准备独立的 Python 3.12；系统已有 `py -3.12` 时直接复用（更快） |
| ffmpeg | 无需预装：脚本自动下载便携版到 `.tools\ffmpeg` 并注入当前进程 PATH，不弹 UAC、不用重启；系统 PATH 里已有 ffmpeg 时优先使用 |
| GPU | NVIDIA 显卡，建议 8 GB 显存以上（RTX 5070 Ti Laptop 12 GB 实测）；无需安装 CUDA Toolkit，PyTorch cu128 自带运行时 |
| CPU 回退 | 无显卡自动切 int8 CPU 模式，可用但明显更慢（约等于或慢于音频实时长度），并会在界面提示 |
| 磁盘 | 依赖 + 模型约 9–10 GB；建议预留 15 GB |
| 网络 | 仅首次下载依赖与模型需要；转写过程不联网 |

**限制**：不做说话人分离；Qwen3-ASR 没有原生词级时间戳，时间轴由对齐模型生成（无对齐模型时退化为
估算并按句切分）；超长音频会按 30 秒切片，跨片语句可能出现重复字；CPU 模式速度有限；不支持实时麦克风转录。

## 界面

| 转录中：真实进度 + 阶段状态 | 完成：预览、复制、打开文件 |
|---|---|
| ![转录中](docs/screenshots/transcribing.png) | ![预览面板](docs/screenshots/preview-panel.png) |

- 任务行五色状态：排队（灰）→ 预处理（蓝）→ 转录中（蓝 + 进度）→ 完成（绿）/ 失败（红）。
- 完成后单击任务行，底部滑出预览：全文、语言、字数、音频时长、耗时、引擎，以及复制/打开/定位按钮。
- 历史侧栏可折叠，长文件名两行折行并支持"展开/收起"；右键可重新预览、定位、重新识别、删除记录、
  删除文件及记录、重命名；标题栏垃圾桶可一键清空（可选是否连输出文件一起删）。

## 与同类方案的差异

| | ASR Transcriber | Buzz | WhisperDesktop | 剪映/在线转写 |
|---|---|---|---|---|
| 默认模型 | Qwen3-ASR-1.7B（可切 faster-whisper） | Whisper 系列 | whisper.cpp | 云端闭源 |
| 中英混说 | 原生支持，术语保留 | 依赖 Whisper，混说易漂移 | 同左 | 通常按单语处理 |
| 引擎可扩展 | 家族适配器 + `capabilities()`，新增同族模型零代码 | 固定 Whisper 家族 | 固定 whisper.cpp | 不可 |
| 时间轴 | 独立对齐角色（ForcedAligner），不绑定引擎 | Whisper 原生时间戳 | 原生时间戳 | 云端 |
| 上手成本 | 双击脚本，自检 + 一键补依赖 | 需选模型/命令行经验 | 需下载模型与配置 | 需登录、上传 |
| 隐私 | 全本地，无上传 | 本地 | 本地 | 音频离开本机 |

## 模型自由：换模型不该是折腾

这是整个软件的设计起点。语音模型一年更新好几代，今天 Qwen3-ASR 在中文上更强，明天可能又冒出更好的开源模型；如果每换一次模型都要重装环境、改代码、重新适配界面，大多数人会干脆不换。

ASR Transcriber 把“模型”和“框架”分开：管道、界面、进度、历史、字幕全部与模型无关，模型差异被内部的引擎适配层吸收。对你来说，换模型就是下拉框里点一下——预设的 Qwen3-ASR-1.7B、Qwen3-ASR-0.6B、faster-whisper large-v3-turbo、large-v3 一键切换；列表之外的模型，把 Hugging Face 名称粘进去，或直接选本地模型文件夹，确认后立即出现在下拉框里，不用重启、不用改配置、不用碰命令行。

你不需要知道什么是 adapter、什么是 `capabilities()`，也不需要为某个模型单独装一套环境。想试新模型就试，不合适再切回来——成本只有一次点击。

## 从下载到出字幕，只需要四次点击

1. 下载约 1 MB 的压缩包（对，只有 1 MB——里面是安装器和源码，不是模型）；
2. 解压，双击 `启动 ASR Transcriber.bat`；
3. 等它自己把 Python、PyTorch、ffmpeg 和模型准备好（仅第一次，约 9 GB，取决于网速）；
4. 把音频或视频拖进窗口，等任务变绿，点一下复制或打开文件。

没有命令行，没有“请先安装 Visual Studio”，没有手动配 PATH。转写过程完全离线，断网也能用；界面中英双语，跟随系统语言，也能随时切换。深色界面、任务队列、真实进度、历史快照——这些不是为了好看，是为了让你在转十几个文件时不用盯着、不用怕丢结果。

## 双引擎：Qwen 的准确率，Whisper 的熟悉度

默认用 Qwen3-ASR-1.7B，是因为在中文、中英混说场景下它的准确率明显高于 Whisper 系（本项目实测 CER 1.58%）。但 Whisper 生态的积累不该被丢掉：软件完整内置 faster-whisper，large-v3-turbo 与 large-v3 都能一键切换，时间戳、语言参数、模型缓存全部照常工作。

想要 Qwen 的中文准确率，还是 Whisper 的熟悉度与多语言覆盖，一次下拉就能换；底层的适配层把两套框架的差异吸收掉，切换成本是零。两边都是一等公民，不是“顺便支持一下”。

## 一个面向全球用户的工具

不是只给中文用户的工具，也不是只给英文用户的工具——两边的用户都不需要迁就另一边的语言。界面跟随系统语言，也可一键切换；README 中英双版内容对等；引擎同时覆盖中文最强的 Qwen3-ASR 和全球最常用的 Whisper 家族。

## 维护与反馈

这是一个个人项目，作者会持续维护：跟进上游模型与依赖的变化，修 bug，认真读每一条 issue。模型生态更新很快，这个软件会跟着更新引擎支持，但不承诺具体功能排期，也不承诺 24 小时响应——能做到的是“提了会看，能修就修”。

中文用户可以直接用中文提 issue，不用先翻译成英文。文档中英双语，界面中英双语；这是一个国人主导的项目，中文反馈是受欢迎的，不是需要将就的例外。

## 工作方式

```
拖入音视频
   │
   ▼
┌────────────────────────────────────────────────────────────┐
│ 管道 Pipeline（与模型无关，可逐段替换）                      │
│ 抽轨 16 kHz mono → VAD 切块 → ASR 识别 → 对齐打轴 → 清洗写盘 │
└───────┬──────────────────┬───────────────────┬─────────────┘
        │                  │                   │
   引擎接口            角色接口             输出/历史
   capabilities()      Aligner              txt / srt
   transcribe()        Diarizer（预留）      JSON 快照
        │                  │
  Qwen3 家族          Qwen3-ForcedAligner
  Whisper 家族        未来：说话人、标点
```

- `engines/qwen3.py` 覆盖整个 Qwen3-ASR 家族（0.6B/1.7B/未来型号只是配置字符串）；
  `engines/faster_whisper.py` 覆盖 turbo/large-v3 全系。
- 对齐器注册在 `aligner` 角色下，输入"音频 + 任意文本"，输出时间轴，不与具体 ASR 引擎耦合。
- 每个引擎按家族声明依赖 extras（`[qwen]`、`[whisper]`），缺依赖时 GUI 检测并提供一键安装。

## 输出、历史与配置

- 输出：`txt` 必选、`srt` 可选，命名取输入文件主名，写入设置里的输出目录（默认 `%USERPROFILE%\Documents\ASR 转录结果`）。
- 历史：`%APPDATA%\asr-transcriber\history.json`，保存路径、时间、引擎、语言、全文与 SRT 快照。
- 配置：`%APPDATA%\asr-transcriber\config.json`；日志：`%APPDATA%\asr-transcriber\logs\`，可在界面"日志"里查看。
- 所有路径都可由环境变量覆盖：`ASR_TRANSCRIBER_HOME`、`ASR_TRANSCRIBER_MODEL_DIR`、`ASR_TRANSCRIBER_OUTPUT_DIR`。

## 开发者

```powershell
# 环境（uv 会按 uv.lock 还原 320 个包）
uv sync --extra qwen --extra whisper --extra vad --extra dev
uv run python -m asr_transcriber --self-check --deep

# 命令行入口（GUI 之外的备用路径）
uv run python -m asr_transcriber "path\to\会议.mp4" --engine qwen3-asr-1.7b --lang auto --srt

# 测试
uv run pytest -m "not gpu and not slow and not gui"
uv run ruff check src tests scripts
```

只准备环境不启动界面：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -NoLaunch`。

> `qwen` extra 里的 `transformers==4.57.6` 是 `qwen-asr 0.0.6` 的硬性依赖：它的模型加载与
> 生成接口依赖该版本的内部 API，放宽版本会在 `from_pretrained`/`generate` 阶段报错。升级
> `qwen-asr` 时需要同步调整这个锁；`whisper` extra 不依赖 transformers。

### 新增一个引擎

方式一（零代码）：在同族型号间切换，编辑 `%APPDATA%\asr-transcriber\engines.local.json`：

```json
{
  "engines": [
    {"engine_id": "qwen3-asr-0.6b", "adapter": "qwen3", "model_id": "Qwen/Qwen3-ASR-0.6B",
     "display_name": "Qwen3-ASR-0.6B（轻量）", "extra": "qwen"}
  ]
}
```

方式二（新家族）：实现 `AsrEngine` 的 `capabilities()` 与 `transcribe()`，注册一个 `EngineSpec` 即可，
管道、GUI、历史、SRT 自动适配。完整示例见 [README 的扩展指南](docs/ARCHITECTURE.md#扩展引擎) 与
`src/asr_transcriber/engines/faster_whisper.py`。

## 界面语言

- **首次启动**：简体/繁体中文系统 → 中文界面，其他语言 → English；判定结果写入配置，之后不再跟随系统变化。
- **随时切换**：标题栏按钮始终显示目标语言——英文界面显示「切换为中文」，中文界面显示 `Switch to English`。切换是原地重建界面，不重启进程，也不影响正在运行/排队的任务。
- **资源化**：英文文案集中在 [`src/asr_transcriber/locales/en.json`](src/asr_transcriber/locales/en.json)，代码里以中文原文作为 key；缺翻译时回退中文并记录 warning，不会崩溃或出现空白。
- **重新判定**：删除 `%APPDATA%\asr-transcriber\config.json`（或换一台机器）后，下次启动会重新按系统语言选择。

## 使用列表之外的模型

引擎下拉框旁的「添加模型」支持两种来源：

1. **Hugging Face 仓库 ID**：例如 `Qwen/Qwen3-ASR-0.6B`，沿用配置里的 `HF_ENDPOINT`（默认 hf-mirror）下载；
2. **本地模型目录**：选择已下载的模型目录（需含 `config.json` 与权重文件），加载时跳过下载。

前提是该模型属于已注册适配器家族（Qwen3-ASR 系列或 faster-whisper 系列）。添加时会校验仓库/目录结构：
成功后立即出现在引擎下拉框（无需重启），并写入 `%APPDATA%\asr-transcriber\engines.local.json`；缺依赖会走现有的 extras 补装提示。
全新架构（没有对应适配器）会明确提示“需要扩展适配器”，不会静默失败；手改配置写错的条目会以
「配置无效：原因」保留在下拉框中（禁用），而不是消失。

## 自测与质量

- 单元/集成测试：**62 passed, 2 skipped**（`pytest -m "not gpu and not slow and not gui"`），覆盖管道、
  VAD 切块、清洗、SRT、历史、输出重命名、引擎家族扩展；GUI 冒烟 2 passed。
- 真实模型端到端（30 秒切片，RTX 5070 Ti Laptop）：音频 CER **1.58%**、关键内容 22/22、RTF 0.390；
  视频 CER 2.53%、20/22、RTF 0.289；SRT 11 条、时间轴单调且落在音频时长内。
- 3 分 45 秒视频的进度取证：抽轨/切块/加载约 35 秒后，转录每 4–12 秒真实前进一次，直到 90% 对齐、
  95% 写盘、100% 完成。报告与产物在 [docs/testing/](docs/testing/)。
- 裸机自举实测（无 Python / uv / ffmpeg，最小 PATH）：准备运行时 **362.2 秒**（uv 16.3s、Python 105.4s、
  PyTorch 213.8s、其余依赖 8.6s、便携 ffmpeg 4.6s、预检 13.3s），详见
  [docs/testing/bootstrap-bare.md](docs/testing/bootstrap-bare.md)。

## 隐私

软件不上传音频、文本、日志；没有账号、没有遥测。模型只在首次使用时从 hf-mirror 下载，之后完全离线。
仓库内的自测报告已去除本机用户名与绝对路径，只保留可复现的相对路径与指标。

## 已知限制

1. 无说话人分离（预留 `diarizer` 角色，尚未接入模型）。
2. Qwen3-ASR 无原生时间戳，依赖 ForcedAligner；对齐模型缺失/超长时退化为估算时间轴。
3. 超长音频按 30 秒切片，块边界可能出现重复字或短句合并。
4. CPU 模式（int8）速度明显慢于 GPU，长音频建议用 GPU。
5. Windows 为主；Linux/macOS 未做发布级验证。
6. 首次下载约 9 GB，受网络影响大。
7. 历史快照会占用磁盘；默认最多 500 条。
8. 中文标点由后处理恢复；英文上下文的逗号/问号保持半角。
9. 不支持实时麦克风、流式转写与字幕烧录。

## 路线图

- [ ] 说话人分离（pyannote / 3D-Speaker）注册为 `diarizer` 角色
- [ ] 标点与 ITN 独立模型角色
- [ ] 长音频流式进度（每块落盘、可中断续跑）
- [ ] macOS / Linux 打包与 CI 产物
- [ ] 更多引擎家族：FunASR / Paraformer、Whisper.cpp

## 致谢

Qwen3-ASR 与 Qwen3-ForcedAligner（通义千问）、faster-whisper（SYSTRAN）、silero-vad、PySide6 与
qfluentwidgets、ffmpeg。没有这些开源项目就没有这个软件。

## License

[MIT](LICENSE)
