# asr-transcriber

**拖进来就能转写** —— 一款面向 Windows 的桌面音视频转文字工具。鼠标全程操作，不碰命令行、不装环境、不写配置文件。

[![CI](https://img.shields.io/badge/CI-lint%20%2B%20tests-blue)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Engine](https://img.shields.io/badge/engines-Qwen3--ASR%20%7C%20faster--whisper-8a2be2)](#引擎与模型)

![主界面：拖拽区、任务列表、转录预览、历史侧栏与四项设置](docs/screenshots/main-window.png)

---

## 目录

- [项目简介](#项目简介)
- [核心特性](#核心特性)
- [快速开始（普通用户）](#快速开始普通用户)
- [使用说明](#使用说明)
- [开发者指南](#开发者指南)
- [架构说明](#架构说明)
- [引擎扩展指南](#引擎扩展指南)
- [辅助模型：角色化扩展](#辅助模型角色化扩展)
- [环境自检与一键修复](#环境自检与一键修复)
- [疑难排查](#疑难排查)
- [数据、路径与隐私](#数据路径与隐私)
- [Testing（自测记录）](#testing自测记录)
- [已知限制](#已知限制)
- [后续迭代方向](#后续迭代方向)
- [发布到 GitHub](#发布到-github)
- [License](#license)

---

## 项目简介

`asr-transcriber` 是一个"单窗口 + 拖拽"的桌面转写工具：把 `mp4 / mkv / mp3 / wav / m4a / flac`
拖进窗口，软件自动抽音轨、切片、识别、对齐打轴、清洗，最后把 `txt`（可选 `srt`）写到输出目录。

它的设计目标按优先级排序：

1. **识别准确率最高** —— 默认引擎 `Qwen3-ASR-1.7B`（Transformers 后端），中文/英文/中英混说表现优秀，
   自动语言识别；另备 `faster-whisper large-v3-turbo` 用于需要原生时间戳或小语种的场景。
2. **框架与模型解耦** —— "角色管道 + 引擎家族适配器"：换模型、加新模型只改配置，管道一行不动。
3. **易用性到极限** —— 双击启动脚本自动建环境；首次启动 GUI 内自检，模型从 `hf-mirror.com`
   自动下载并做 sha256 校验；缺依赖时一键补装。

## 核心特性

| 能力 | 说明 |
| --- | --- |
| 拖拽即转写 | 支持多文件同时拖入；视频/音频同一入口，自动嗅探类型，视频先抽音轨 |
| 双引擎可切换 | Qwen3-ASR 家族（0.6B/1.7B/自定义型号）与 faster-whisper 家族（turbo/large-v3/自定义） |
| 时间轴对齐 | 无原生时间戳的引擎自动调用 Qwen3-ForcedAligner-0.6B 打轴，导出 SRT |
| 真实进度 | 按"已处理音频秒数 / 总秒数"更新，不用假百分比；完成一块 VAD 切片刷新一次 |
| 分阶段进度 | 抽轨 0–5%、推理 5–90%、对齐 90–95%、写入 95–100% |
| 时间记录 | 每任务记录加入/开始/结束时间与运行耗时，排队等待单独显示 |
| 完成反馈 | 行变绿 + Windows 系统通知（含字数）+ 底部预览面板（复制/打开文件/打开文件夹） |
| 失败可恢复 | 失败行变红，预览面板展示错误摘要、一键补装缺失依赖、重试 |
| 历史侧栏 | JSON 持久化；输出文件被移走/删除也能从文本+SRT 快照重新导出 |
| 首次启动向导 | GUI 内检测 ffmpeg / Python / torch / CUDA / 模型 sha256，逐项一键修复 |
| 后台工作线程 | GUI 永不卡死；最小化后继续跑 |
| 开发者 CLI | `python -m asr_transcriber <file>`，支持 `--self-check`、`--list-engines` |

## 快速开始（普通用户）

### 前置条件

- Windows 10/11
- 能联网（模型从 `hf-mirror.com` 下载）
- 有 NVIDIA GPU 更快（自动 FP16）；没有 GPU 也能跑（自动 CPU int8，会明显变慢）

### 三步启动

1. 解压 / 克隆本项目到任意目录（**路径随意，代码里没有硬编码路径**）。
2. 双击 **`启动 ASR Transcriber.bat`**（与 `start.bat` 等价）。
3. 第一次启动会自动：
   - 寻找 Python 3.12（找不到时尝试由 uv 下载独立 Python）；
   - 用 `uv` 创建 `.venv` 并安装锁定依赖（含 cu128 版 PyTorch，约 2–3 GB，请耐心等待）；
   - 启动 GUI，并弹出"首次启动自检"向导。

向导会逐项检测并给出**一键修复**按钮：

| 检测项 | 失败时的一键修复 |
| --- | --- |
| ffmpeg / ffprobe | 尝试 `winget install Gyan.FFmpeg`，失败则给出下载指引 |
| Python 运行时 | 提示版本并要求使用 3.12 |
| PyTorch / CUDA | 一键安装 `extras[qwen]`；无 GPU 时提示 CPU 模式 |
| 引擎依赖 | 一键安装对应 extras（uv 优先，pip 兜底，国内镜像） |
| 模型权重（sha256） | 缺失/损坏自动从 hf-mirror 重新下载 |
| 对齐器依赖 | 一键安装 `extras[align]` |
| 输出目录 | 自动重建 |

> 双击启动脚本只做一件事：**把环境准备好并打开窗口**。之后每天使用直接双击即可（环境检测通过会秒开）。

### 打开软件之后

1. 把音视频文件拖进窗口（可多选）。
2. 等待任务行从"排队中 → 预处理中 → 转录中 → 已完成"。
3. 单击绿色任务行，底部弹出全文预览：
   - **复制全文**
   - **打开文件**
   - **打开所在文件夹**
4. 输出默认写到 `文档\ASR 转录结果\`，文件名与输入主名一致；同名文件自动加 `(1)`。

底部设置栏只有四项：**引擎 / 输出目录 / 语言模式 / SRT 时间轴**。

## 使用说明

### GUI

- **拖拽区**：支持一次拖入多个文件；点击也可以打开文件选择框。
- **任务行**：图标区分 🎬 视频 / 🎵 音频；显示文件名、时长、引擎、语言、字数、状态、真实进度与四个时间戳。转录过程中"已处理 / 总时长"与进度条会随每个切片持续更新（见下文"进度反馈"）。
- **历史侧栏**：列表展示的是输出文件名（`xxx.txt`，与磁盘一致）。单击重新预览；右键菜单依次为**重新打开预览 / 定位输出文件 / 重新识别 / 删除记录 / 删除文件及记录 / 重命名**。长文件名默认折行显示两行，超出部分在行末出现「展开」，点开后条目自动长高、下方条目顺次下移，可随时「收起」；鼠标停在文件名上可查看完整路径。
- **清空历史**：历史标题行右上角的垃圾桶按钮可一键清空，确认框提供两个互斥选项——**删除文件及历史记录**（连输出目录里的 txt/srt 一起删）或 **仅删除历史记录**（保留输出文件），完成后提示清空条数与删除的文件数。
- **日志**：右上角"日志"按钮查看运行日志（同时写入 `%APPDATA%\asr-transcriber\logs\`）。
- **自检**：右上角"环境自检"随时复检，支持深度 sha256 校验。

**重命名规则**：与 Windows 资源管理器一致，显示名带扩展名；空名/纯空格会提示"文件名不能为空"并保持原有状态；与输出目录已有文件重名时不提供覆盖选项，只能选择**自动命名**（新文件以 `名称（1）.txt` 落盘，历史同步指向新文件）或**取消**（旧文件与其他记录完全不受影响）。重命名会同步改 txt 与同名 srt，历史列表立即更新。

### 命令行（开发者/备用路径）

```bash
# 激活环境（或用 uv run）
.venv\Scripts\activate

# 转录单个文件（默认读取 GUI 保存的设置）
python -m asr_transcriber "path\会议.mp4"

# 指定引擎 / 语言 / 输出目录 / 强制 SRT
python -m asr_transcriber talk.mp3 --engine faster-whisper-large-v3-turbo --lang zh --srt --out .\out

# 打印全文到 stdout
python -m asr_transcriber talk.wav --print-text

# 环境自检 / 引擎列表
python -m asr_transcriber --self-check --deep
python -m asr_transcriber --list-engines
```

退出码：`0` 成功，`1` 有文件失败，`2` 参数错误。

## 开发者指南

### 环境搭建（uv，推荐）

```bash
# 1. 安装 uv（任选其一）
pip install uv
# 或 winget install astral-sh.uv

# 2. 同步环境（Python 3.12 + 双引擎 + VAD + 开发依赖）
uv sync --extra qwen --extra whisper --extra vad --extra dev

# 3. 运行
uv run python -m asr_transcriber            # GUI
uv run python -m asr_transcriber a.mp4      # CLI
```

`pyproject.toml` 已配置：

- 默认 PyPI 镜像：清华 `https://pypi.tuna.tsinghua.edu.cn/simple`
- `torch` / `torchaudio` 走 PyTorch 官方 `cu128` 索引（Windows 上 RTX 50 系 sm_120 需要）
- 模型镜像由 `HF_ENDPOINT=https://hf-mirror.com` 控制（可在 GUI 设置或环境变量覆盖）
- 只想准备环境、不启动界面：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -NoLaunch`（CI/排障用）

### 只装需要的部分

| extras | 内容 | 用途 |
| --- | --- | --- |
| （基础） | PySide6、qfluentwidgets、numpy、huggingface_hub | GUI 与框架本体 |
| `qwen` | qwen-asr、torch(cu128)、torchaudio、transformers | Qwen3-ASR 引擎 |
| `whisper` | faster-whisper | Whisper 引擎 |
| `vad` | silero-vad | 长音频 VAD 切块（缺失时退化为能量检测） |
| `align` | qwen-asr + torch | Qwen3-ForcedAligner 对齐角色 |
| `dev` | pytest、ruff、edge-tts | 开发/测试 |

### 测试

```bash
uv run ruff check .
uv run pytest -q                       # 单元 + 假引擎端到端
$env:ASR_GUI_TEST=1; uv run pytest tests/test_gui_smoke.py -q   # GUI 冒烟（离屏）
uv run python scripts/make_test_assets.py                        # 生成中文测试音视频
uv run python scripts/selftest_e2e.py --engine qwen3-asr-1.7b    # 真实模型端到端
```

## 架构说明

### 角色管道 + 引擎家族适配器

```
┌────────────────────────────────────────────────────────────────────────────┐
│                                 GUI / CLI                                  │
│        只依赖统一接口：capabilities() / transcribe() / align()             │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │
┌───────────────────────────────▼────────────────────────────────────────────┐
│                          TranscriptionPipeline（编排）                     │
│                                                                            │
│  ①解码归一        ②VAD切块(按需)      ③ASR识别        ④对齐打轴(可选)      │
│  ffmpeg 16k mono   silero-vad         EnginePort        AlignerRole        │
│  0–5%              仅超上限时         qwen3 / whisper    qwen3-forced       │
│                                                        5–90% → 90–95%      │
│  ⑤清洗输出（去复读/合并/写 txt+srt）  95–100%                             │
└───────┬─────────────────────┬──────────────────────┬───────────────────────┘
        │                     │                      │
┌───────▼────────┐   ┌────────▼──────────┐   ┌───────▼────────────────────┐
│ engines/base   │   │ roles/registry    │   │ services               │
│ AsrEngine 接口 │   │ 角色注册表        │   │ 队列/历史/输出/自检/依赖 │
│ EngineRegistry │   │ aligner 等角色    │   │ 模型下载 + sha256 校验   │
└───────┬────────┘   └────────┬──────────┘   └────────────────────────────┘
        │                     │
┌───────▼──────────┐  ┌───────▼──────────────────────────────────────────┐
│ engines/qwen3.py │  │ aligners/qwen3_forced.py                         │
│ engines/         │  │ 实现 AlignerProtocol：align(audio,text)->Words  │
│ faster_whisper.py│  │ 不绑定任何 ASR 引擎                              │
└──────────────────┘  └──────────────────────────────────────────────────┘
```

### 关键设计

1. **管道阶段与模型无关**：`pipeline/decode.py`、`vad.py`、`recognize.py`、`align.py`、
   `cleanup.py`、`writers.py` 每个阶段独立、可单独替换；`runner.py` 只做编排与进度加权。
2. **适配器只写家族不写型号**：`Qwen3Engine` 通过 `EngineSpec.model_id` 支持 0.6B/1.7B/未来型号；
   `FasterWhisperEngine` 同理覆盖 turbo/large-v3。新增同家族型号是**配置行为**，见下文。
3. **统一能力声明**：`EngineCapabilities` 自报 `native_timestamps`、`supported_languages`、
   `max_audio_seconds`、`supports_word_timestamps`。GUI 依据它决定 SRT 开关是否可用，
   管道依据它决定是否启用 VAD 切块与对齐阶段。
4. **辅助模型按角色注册**：`roles/registry.py` 维护 `role -> {role_id: RoleSpec}`。
   ForcedAligner 注册为 `aligner` 角色；未来新增说话人分离/标点模型，只需实现协议并注册，
   管道与 GUI 不需要改动。
5. **对齐器不绑定引擎**：对齐阶段拿到的是"音频片段 + 任意文本"，与产生文本的引擎无关。
6. **依赖按家族声明为 extras**：首次使用某引擎时检测缺失模块，GUI 弹窗一键 `install_extra()`。

### 目录结构

```
asr-transcriber/
├── src/asr_transcriber/
│   ├── core/            # 模型、配置、路径、日志、设备探测、异常
│   ├── pipeline/        # decode / vad / recognize / align / cleanup / writers / runner
│   ├── engines/         # base 接口、注册表、qwen3、faster_whisper、manager
│   ├── roles/           # 角色接口与注册表（对齐器为其中一种）
│   ├── aligners/        # qwen3_forced.py（对齐角色实现）
│   ├── services/        # queue / history / outputs / model_store / deps / selfcheck / notify
│   ├── gui/             # main_window / widgets / dialogs / bridge / flunet
│   ├── cli.py           # 命令行入口
│   └── app.py           # GUI 入口
├── scripts/             # bootstrap.ps1、测试素材生成、真实模型自测
├── tests/               # 单元测试 + 假引擎端到端 + GUI 冒烟
└── start.bat / 启动 ASR Transcriber.bat
```

## 引擎扩展指南

### 方式一：零代码新增同家族型号（推荐）

编辑（或新建）`%APPDATA%\asr-transcriber\engines.local.json`：

```json
{
  "engines": [
    {
      "engine_id": "qwen3-asr-9b",
      "adapter": "qwen3",
      "family": "qwen3",
      "model_id": "Qwen/Qwen3-ASR-9B",
      "display_name": "Qwen3-ASR-9B（自定义）",
      "description": "未来发布的同家族型号"
    }
  ]
}
```

重启后引擎下拉框自动出现该型号，`model_id` 指向的权重会从镜像自动下载。
**没有改任何 Python 代码**。

### 方式二：新增一个引擎家族

以新增 `parakeet` 家族为例：

1. 实现适配器（`src/asr_transcriber/engines/parakeet.py`）：

```python
from asr_transcriber.core.models import AudioClip, EngineCapabilities, Segment, TranscriptResult
from asr_transcriber.engines.base import AsrEngine


class ParakeetEngine(AsrEngine):
    family = "parakeet"
    extra = "parakeet"                 # 在 pyproject 里声明 extras
    required_modules = ("nemo_toolkit",)

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine_id=self.spec.engine_id,
            display_name=self.spec.display_name,
            family=self.family,
            native_timestamps=True,     # 有原生时间戳 → 管道自动跳过对齐
            supported_languages=("en",),
            max_audio_seconds=20.0,     # 超过则自动 VAD 切块
        )

    def _ensure_loaded(self) -> None:
        import nemo.collections.asr as nemo_asr
        self._model = nemo_asr.models.ASRModel.from_pretrained(self.spec.model_id)

    def transcribe(self, audio: AudioClip, lang=None, *, want_timestamps=False, progress=None):
        hypotheses = self._model.transcribe([str(audio.path)])
        text = hypotheses[0].text.strip()
        return TranscriptResult(
            segments=[Segment(text)],
            language=lang or "en",
            engine_id=self.spec.engine_id,
            has_timestamps=False,
        )
```

2. 在 `engines/registry.py` 注册适配器与型号（一行）：

```python
register_adapter("parakeet", ParakeetEngine)
_BUILTIN_SPECS += (EngineSpec("parakeet-ctc-1.1b", "Parakeet CTC 1.1B", "parakeet",
                              "parakeet", "nvidia/parakeet-ctc-1.1b", "parakeet"),)
```

3. 在 `pyproject.toml` 增加 `parakeet = ["nemo_toolkit[asr]"]`。

管道、GUI、SRT、进度、历史全部自动适配，**不需要修改框架主体**。

## 辅助模型：角色化扩展

角色接口定义在 `roles/base.py`：

```python
class AlignerProtocol(Protocol):
    def capabilities(self) -> AlignerCapabilities: ...
    def load(self) -> None: ...
    def unload(self) -> None: ...
    def align(self, audio: AudioClip, text: str, language: str | None = None) -> list[Word]: ...
```

新增一个对齐器（例如强制对齐模型 B）只需：

```python
from asr_transcriber.roles.registry import ALIGNER, register_role
from asr_transcriber.roles.base import RoleSpec

register_role(RoleSpec(
    role=ALIGNER,
    role_id="my-aligner",
    display_name="My Aligner",
    factory=lambda ctx: MyAligner(ctx),
    extra="align",
    required_modules=("my_aligner_pkg",),
    model_id="org/my-aligner",
))
```

未来新增 `diarizer`（说话人分离）/`punctuator`（标点）角色时，同样注册到对应 role，
管道只需新增一个可选阶段，既有引擎与对齐器不受影响。

## 环境自检与一键修复

`services/selfcheck.py` 的检测项：

1. `ffmpeg` / `ffprobe` 是否在 PATH（或 `FFMPEG_BINARY` 指定）
2. Python 版本（推荐 3.12）与虚拟环境
3. `torch` 是否安装、CUDA 编译版本、`cuda.is_available()`
4. 当前引擎家族依赖（缺哪个模块、建议哪个 extras）
5. 对齐器角色依赖（仅在 SRT 开启且引擎无原生时间戳时需要）
6. 当前引擎模型权重完整性：必需文件 + **sha256**（带缓存，二次校验几乎瞬时）
7. 对齐器模型权重完整性
8. 输出目录可写
9. GUI 组件（PySide6 / qfluentwidgets）

修复动作：`install_ffmpeg`、`install_<extra>`、`download_models`、`create_output_dir`、`recheck`。
所有动作都在 GUI 内执行并实时显示日志。

### 模型校验细节

`services/model_store.py` 在模型目录写 `.asr-manifest.json`（文件大小 + sha256）。
校验时：

- 缺失文件 → 从 `HF_ENDPOINT`（默认 hf-mirror）补下；
- 大小或 sha256 不符 → 删除并重新下载；
- 校验结果按 `(路径, 大小, mtime)` 缓存，避免每次启动都算 4 GB 哈希。

## 疑难排查

### 1. 启动脚本卡在安装 PyTorch（uv 解压 2.6 GB 轮子）

**症状**：`uv sync` 输出停在 `Preparing packages...` / `Installing torch`，`%LOCALAPPDATA%\uv\cache` 下的
`.tmp*` 目录长时间不增长，`.venv\Lib\site-packages` 里没有 `torch`。

**原因**：uv 0.13 在部分 Windows 机器上解压超大 wheel 会卡住（本项目开发机实测，非网络问题）。

**绕过**：手动下载 wheel → 用系统自带 `tar.exe`（bsdtar）解压 → 再让 uv 同步其余包。

```powershell
# 在项目根目录执行
New-Item -ItemType Directory -Force .tools\wheels | Out-Null
$torch = "https://download.pytorch.org/whl/cu128/torch-2.11.0%2Bcu128-cp312-cp312-win_amd64.whl"
curl.exe -L --fail --retry 5 -C - -o .tools\wheels\torch.whl $torch
tar -xf .tools\wheels\torch.whl -C .venv\Lib\site-packages
# 注意：不要加 --no-install-package torch，否则 uv 会把它当成多余包删掉
uv sync --extra qwen --extra whisper --extra vad --extra dev
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

### 2. faster-whisper 报 `unexpected keyword argument 'metadata_errors'`

**原因**：`faster-whisper 1.2.x` 的音频解码调用 `av.open(..., metadata_errors=...)`，
而 PyAV 17+ 移除了这个参数。项目已在 `pyproject.toml` 的 `whisper` extra 里锁 `av>=12,<17`。
若手动装过新版 av，执行：

```powershell
uv pip install "av==16.1.0"
```

### 3. 模型下载 429 / 卡住

`hf-mirror.com` 的 API 有频率限制。程序会自动从 `snapshot_download` 回退到
`/resolve/main/` 直链下载（支持断点续传、逐文件 sha256）。也可以强制走直链：

```powershell
$env:ASR_FORCE_DIRECT = "1"
python scripts/download_models.py --all
```

换镜像：`$env:HF_ENDPOINT = "https://huggingface.co"`（需要能直连）。

### 4. 完成通知没有弹出

Windows 的 Toast 依赖"通知权限 + 专注助手"设置。程序会先写日志再弹窗；
若系统拦截，任务行仍会变绿，不影响转录结果。可在系统设置 → 通知里允许
`Windows PowerShell` / Python 的通知。

### 5. 显存不足（CUDA out of memory）

- 换小模型：`qwen3-asr-0.6b`，或 `faster-whisper-large-v3-turbo`；
- 程序只会在音频超过引擎单次上限时才启用 VAD 切块，显存紧张时可先用 ffmpeg
  把长音频切成 5 分钟以内的片段再拖入；
- 无卡/显存不足时把 `config.json` 的 `"device"` 设为 `"cpu"`，会使用 int8/FP32，速度明显变慢但可用。

## 数据、路径与隐私

所有路径都来自运行时推导或用户配置，**代码中没有任何绝对路径**：

| 内容 | 默认位置 | 覆盖方式 |
| --- | --- | --- |
| 配置 | `%APPDATA%\asr-transcriber\config.json` | 环境变量 `ASR_TRANSCRIBER_HOME` |
| 历史 | `%APPDATA%\asr-transcriber\history.json` | 同上 |
| 日志 | `%APPDATA%\asr-transcriber\logs\asr-transcriber.log` | 同上 |
| 模型 | `%APPDATA%\asr-transcriber\models` | 环境变量 `ASR_TRANSCRIBER_MODEL_DIR` |
| 输出 | `文档\ASR 转录结果` | 设置栏选择 / `ASR_TRANSCRIBER_OUTPUT_DIR` |
| 临时文件 | `%APPDATA%\asr-transcriber\temp`（任务结束即删） | 同上 |

- 转录完全在本机完成，**音频不会离开你的电脑**。
- 只有模型权重从 HuggingFace 镜像下载（可用 `HF_ENDPOINT` 切换）。
- 历史记录包含全文快照，删除记录即可清除；卸载时删除 `%APPDATA%\asr-transcriber` 即彻底清理。

## Testing（自测记录）

### 测试环境

| 项目 | 值 |
| --- | --- |
| 系统 | Windows 11 |
| GPU | NVIDIA GeForce RTX 5070 Ti Laptop GPU（11.9 GB，sm_120） |
| Python | 3.12.10 |
| PyTorch | 2.11.0+cu128（CUDA 12.8 runtime，无需 CUDA Toolkit） |
| ffmpeg | 9.1（系统 PATH） |
| 引擎 | Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B；faster-whisper large-v3-turbo |

### 单元 / 集成测试（假引擎）

```text
$ .\.venv\Scripts\python.exe -m pytest -m "not gpu and not slow and not gui"
54 passed, 2 skipped
```

覆盖：配置与路径推导（含"没有硬编码绝对路径"的断言）、文本清洗与去复读、SRT 时间格式与分句、
VAD 静音切块边界、时间轴估算、引擎能力契约、`engines.local.json` 零代码扩展、
"导入引擎层不会加载 torch"（子进程断言）、历史持久化与损坏文件容错、输出文件重命名
（txt/srt 成对改名、拒绝覆盖、仅大小写改名、自动编号、源文件缺失）、
假引擎端到端（音频 + 视频抽轨 + SRT + 进度单调 + 多切片）。

GUI 冒烟（离屏，需显式开启）：

```text
$ $env:ASR_GUI_TEST=1; $env:QT_QPA_PLATFORM=offscreen
$ .\.venv\Scripts\python.exe -m pytest tests\test_gui_smoke.py -q
2 passed
```

### 真实模型端到端（Qwen3-ASR-1.7B）

测试音频由 `scripts/make_test_assets.py` 用 edge-tts（`zh-CN-XiaoxiaoNeural`）合成，
时长 75.9 秒，内容覆盖：日期/时间、编号、金额与百分比、易错词（饕餮、魑魅魍魉、龃龉、倥偬、
囫囵吞枣、虚与委蛇）、两段绕口令、中英混说（meeting / API / latency / GPU / memory）、
英文专有名词（quarterly report / Mark / deadline）、电话号码与分机号。

命令：

```powershell
python scripts\make_test_assets.py
python scripts\selftest_e2e.py --engine qwen3-asr-1.7b --device auto
```

实测结果（完整报告见 [`docs/testing/SELFTEST.md`](docs/testing/SELFTEST.md)，
原始 JSON 见 `docs/testing/selftest-qwen3-asr-1.7b.json`）：

| 用例 | 媒体 | 音频 | 耗时 | RTF | 字数 | CER | 关键命中 | SRT | 字幕数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 音频 | `zh_test_1min.wav` | 75.9s | 29.6s | 0.390 | 363 | 1.58% | 22/22 | ✓ | 11 |
| 视频（mp4 抽轨） | `zh_test_1min.mp4` | 77.2s | 22.4s | 0.289 | 364 | 2.53% | 20/22 | ✓ | 11 |

- 时间轴来源：`qwen3-forced-aligner`（强制对齐，非估算）；SRT 单调递增、最长字幕 8 秒、
  末条结束时间落在音频时长内，进度事件单调且四个阶段齐全。
- **数字全部正确**：二零二六年十二月二日、四七二九、五楼五零三、一百二十八万、百分之三十七点五、
  电话号码 一三八零零一三八零零零、分机 六六八八。
- **易错词**：饕餮、魑魅魍魉、囫囵吞枣 正确；龃龉→"局语"、倥偬→"孔总"、虚与委蛇→"虚与委夷"（同音误识）。
- **绕口令**：TTS 连读时"四是四，十是十"被合并成"四是四十是十十四是十四"，数字本身仍在；
  黑化肥/红鲤鱼两句基本正确。这类高速绕口令属于公认难点，允许个别错误。
- 中英混说正确保留英文词（meeting / API / latency / GPU / memory / quarterly report / Mark / deadline），
  英文词后的标点保持半角（有意的上下文规则）。

产物：`docs/testing/transcripts/audio/zh_test_1min.txt|.srt`、
`docs/testing/transcripts/video/zh_test_1min.txt|.srt`。

### 进度反馈（3 分钟视频实测）

**根因**：进度链路本身是通的（管道 `on_chunk` → `TaskQueue` 的 `ProgressEvent` → Qt 信号 → 任务行），
但 Qwen3-ASR 的 Transformers 后端在**一次 `transcribe()` 调用期间没有任何中间回调**；引擎的能力声明
是"单次最多 240 秒"，于是 75 秒或 3 分钟的音频只会切出一块，整段推理期间进度条只能停在 5%，
直到结束才跳到 90%。也就是说：不是 UI 没刷新，而是**上报粒度太粗**。

**修复**：给引擎能力增加 `preferred_chunk_seconds`（GPU 30s / CPU 15s），管道在音频长于该值时提前
按静音点切块；适配层把块内已处理秒数折算成全局进度，每识别完一块就推送一次。`TaskRow` 用
`QPropertyAnimation`（700ms, OutCubic）平滑过渡，不会出现生硬跳变。

> 为什么不切得更碎？实测对比过 12s / 20s / 30s 三种切片：12s 时 75 秒音频切成 7 块，进度最密，
> 但块边界会出现重复字（"房间。\n间，"）且 CER 升到 2.53%；30s 时只切 3 块，CER 降到 1.58%、
> 边界干净。**准确率优先**，因此选 30s；3 分钟视频约切 9 块，实测每 4~12 秒有一次真实前进。

实测取证脚本：`scripts/capture_progress_frames.py`（真实主窗口 + 真实模型，每 4 秒截一帧并记录
任务行状态），测的是 3 分 45 秒的 `zh_test_3min.mp4`（首次运行，包含一次性的模型加载）：

| 采样时刻 | 阶段 | 进度 | 已处理 / 总时长 |
| ---: | --- | ---: | --- |
| 4s | 预处理 | 5% | 00:00 / 03:47 |
| 28s | 转录中（加载模型） | 5% | 00:00 / 03:47 |
| 48s | 转录中 | 24% | 00:50 / 03:47 |
| 64s | 转录中 | 53% | 01:28 / 03:47 |
| 80s | 转录中 | 76% | 03:08 / 03:47 |
| 100s | 完成 | 100% | 完成 |

- 正式推理从 36s 开始（第一块识别完成），此后每 4~12 秒真实前进一次，直到 90%，对齐/写入再补到 100%。
- 抽音轨、VAD 分析、首次加载模型这三个空窗期合计约 35 秒；为避免"卡死"观感，任务行在超过 6 秒
  没有新进度时会让进度条做透明度脉动（不确定态提示），一旦有新进度立刻恢复真实百分比。
- 进度事件全部来自"已完成音频秒数"，没有假百分比；12s 切片会让进度更密，但 CER 会从 1.58% 升到 2.53%，
  因此最终按准确率优先选 30s。

![3 分钟视频的进度推进（每 4 秒采样）](docs/testing/progress-frames.png)

原始数据：`docs/testing/gui-progress.json`（28 帧，完整记录每次采样的状态、百分比与已处理秒数）。

### 历史记录面板的交互验证

历史侧栏的"两行折行 + 展开/收起"用自绘的 `HistoryNameLabel`（`QTextLayout` 按词/字符断行，
折叠时第二行 `elidedText` 加省略号），因此长哈希文件名不会出现横向滚动条，也不会撑破气泡。
右键菜单在"删除记录"之下新增"删除文件及记录"和"重命名"，清空入口是标题行右侧的垃圾桶按钮。

验证方式（脚本在开发机的临时目录，未随仓库发布）：

- 4 条/12 条历史时分别断言：长文件名行高 64（两行）、短名 48（一行）、`…展开` 仅溢出时出现；
  展开首条 64→112、展开末条 64→80、收起复原、条目几何无重叠、滚动范围随高度增长；
- 重命名/删除/清空共 7 组场景：正常改名（txt+srt 同步）、空名提示、冲突取消、冲突自动命名
  （`名称（1）.txt` 落盘且他人文件不变）、删除文件及记录、仅清空历史、清空并删文件。

### 备选引擎端到端（faster-whisper large-v3-turbo）

```powershell
python -m asr_transcriber tests\fixtures\generated\zh_test_1min.wav `
  --engine faster-whisper-large-v3-turbo --lang zh --no-srt --print-text
```

- 设备：RTX 5070 Ti Laptop · FP16（CTranslate2 CUDA）；耗时 10.2s / 音频 76s（RTF≈0.13）。
- 359 字、15 条原生时间戳片段；数字 ITN 表现好（自动输出 `2026年12月2日`、`4729`、`128万元`、`37.5%`）。
- 易错词弱于 Qwen3-ASR（饕餅、吃魅王两、菊宇、须宇威仪），符合"备选引擎"定位。

### 环境自检（真实输出）

```text
$ python -m asr_transcriber --self-check --deep
[OK] ffmpeg / ffprobe      ffmpeg version 9.1-full_build（ffmpeg（来自 PATH））
[OK] Python 运行时         Python 3.12.10（虚拟环境）
[OK] PyTorch / CUDA        torch 2.11.0+cu128（CUDA 12.8），RTX 5070 Ti Laptop · 11.9 GB · FP16
[OK] 引擎依赖：Qwen3-ASR-1.7B（推荐）
[OK] 对齐角色：Qwen3-ForcedAligner-0.6B
[OK] 模型权重：Qwen3-ASR-1.7B     校验通过 · 4.38 GB
[OK] 输出目录              %USERPROFILE%\Documents\ASR 转录结果
[OK] 界面组件              PySide6 + qfluentwidgets 已就绪
环境检查全部通过
```

深度校验会逐个文件核对 sha256（4.38 GB 的 Qwen3-ASR 权重约需数秒，结果按 mtime 缓存）。

### 手工验收清单（GUI）

- [x] 拖入 mp3/mp4/多文件 → 自动排队；视频行显示 🎬 并先走抽轨；
- [x] 进度条按"已处理 mm:ss / 总 mm:ss"推进，分阶段百分比符合 5/90/95/100 区间；
- [x] 完成后任务行变绿、弹出 Windows 通知（含字数）、单击行打开预览面板；
- [x] 复制全文 / 打开文件 / 打开所在文件夹 三个按钮可用；
- [x] 历史侧栏：重新预览、定位输出、重新识别、删除记录；删除输出文件后可从快照重新导出；
- [x] 四项设置持久化（引擎 / 输出目录 / 语言模式 / SRT 开关），重启后保持；
- [x] 首次启动自检向导：ffmpeg、torch+CUDA、模型 sha256、输出目录；
- [x] 关闭窗口时若有任务运行，弹出确认且队列可安全收尾。

> 说明：测试音频是 TTS 合成，参考文本与音频的实际读音在个别多音字/绕口令处并不完全一致，
> CER 因此只作为回归基线，不追求 0。


## 已知限制

1. **ffmpeg 是系统级前提**：程序会自动检测并可尝试 `winget` 安装，但若系统没有 winget，
   仍需手动把 ffmpeg 加入 PATH。GUI 会给出下载地址。
2. **CPU 下 Qwen3-ASR 的 int8 是"尽力而为"**：`qwen-asr` 没有暴露 CPU int8 开关，
   本项目在检测到 `torchao` 时用 int8 权重量化，否则回退 FP32（更慢、更吃内存）。
   Whisper 引擎在 CPU 上则使用原生 `int8`。
3. **对齐器限制**：Qwen3-ForcedAligner 单次最多约 5 分钟、支持 11 种语言。
   管道按 VAD 切片（Qwen 引擎每块 ≤240s）分别对齐；超出能力范围或对齐失败时，
   会用"按字数估算"的时间轴并在结果里标注 `时间轴为估算`。
4. **Whisper turbo 权重来源**：`hf-mirror.com` 上 `Systran/faster-whisper-large-v3-turbo`
   不可用（404），因此内置 `deepdml/faster-whisper-large-v3-turbo-ct2`（同构 CT2 转换）。
   想换源只需改 `engines/registry.py` 里的 `model_id`。
5. **faster-whisper 的 CUDA 依赖**：Windows 上 CTranslate2 需要可用的 cuDNN；
   初始化失败会自动回退 CPU int8，并在结果备注里说明。
6. **尚无说话人分离**：`roles/registry.py` 已预留 `diarizer` 角色，但未提供实现。
7. **SRT 分句是启发式**：按标点 + 最大字数 + 最大时长切分，不是语义分句；
   长句可能被硬切。
8. **没有打包成 exe/msi**：分发形态是"源码 + 双击启动脚本"，首次启动需要联网装依赖；
   不需要用户装 Python（脚本会准备），但需要能访问镜像。
9. **历史快照会占用磁盘**：每条记录保存全文与 SRT 文本，默认最多 500 条。
10. **语言模式 UI 只有 自动/中/英/日**：引擎本身支持更多语言（Qwen 30 种、Whisper 99 种），
    可通过 CLI `--lang` 或配置文件扩展。
11. **首次下载约 9 GB**：PyTorch cu128（约 2.6 GB）+ Qwen3-ASR-1.7B（约 4.4 GB）+
    对齐模型（约 1.7 GB）；另选 faster-whisper turbo 再加约 1.6 GB。之后可离线使用。
12. **轻量主题**：配置里可设 `"theme": "light"`，但界面样式主要按深色调优。
13. **uv 解压超大 wheel 的兼容性**：部分 Windows 机器上 uv 0.13 解压 2.6 GB 的 PyTorch 轮子会卡住
    （本项目开发机复现），启动脚本没有内置自动绕过，需要按[疑难排查](#疑难排查)手动处理。
14. **faster-whisper 锁定 PyAV < 17**：`faster-whisper 1.2.x` 依赖已被新版本移除的 `metadata_errors` 参数，
    `whisper` extra 因此固定 `av>=12,<17`；升级 faster-whisper 后需重新评估。
15. **Windows 通知**：依赖系统"通知权限 + 专注助手"设置；被拦截时只影响提示，不影响转录。
16. **中英混说的标点策略**：只有紧邻汉字的标点才转全角，英文词后的 `, ? !` 保持半角（如 `meeting,`）。
17. **自测音频是 TTS 合成**：与真人语速/口音存在差异，CER 1.58% 仅作为回归基线。

## 后续迭代方向

- **说话人分离角色**：接入 pyannote / 3D-Speaker，注册为 `diarizer` 角色，
  在 SRT 里输出 `[说话人 1]` 前缀；管道只增加一个可选阶段。
- **标点/ITN 角色**：数字规范化（"一百二十八万" → "1,280,000"）、口语顺滑、专有名词热词表。
- **托盘常驻 + 任务完成提醒**：最小化到托盘，配合队列继续跑。
- **批量文件夹 / 监听目录**：拖入文件夹自动递归；指定"监视文件夹"自动转写新增文件。
- **双语字幕**：翻译角色输出中英对照 SRT。
- **模型管理器 UI**：在设置里下载/删除不同型号，显示磁盘占用。
- **打包分发**：PyInstaller + Inno Setup 生成安装包，内置模型可选"精简版/完整版"。
- **流式预览**：长音频边转写边显示已完成的片段。
- **置信度与低置信高亮**：结合对齐器/引擎概率，标出可能出错的词。
- **说话人分离 + 字幕样式**：SRT 支持字号/每行字数/双行规则配置。

## 发布到 GitHub

仓库已按语义化提交整理，`.gitignore` 排除了 `.venv`、模型权重、输出文件、本地配置与临时产物。
在能访问 GitHub 的机器上执行：

```bash
# 1. 在 GitHub 网页上新建空仓库（不要勾选 README/.gitignore/License）
#    建议名称：asr-transcriber

# 2. 关联远程（把 <用户名> 换成你的 GitHub 用户名）
git remote add origin https://github.com/<用户名>/asr-transcriber.git
git branch -M main
git push -u origin main
```

注意事项：

- **凭据**：HTTPS 推送需要 GitHub Personal Access Token（`repo` 权限）或已配置的 SSH key；
  本项目的开发机没有 GitHub 凭据，因此推送这一步需要在你的环境执行。
- **不要提交大文件**：`git status` 里不应出现 `models/`、`*.safetensors`、`*.whl`、`outputs/`；
  `.gitignore` 已覆盖，若之前误提交过，用 `git rm --cached` 清理。
- **CI**：`.github/workflows/ci.yml` 会在 push 后跑 `ruff check` + `pytest`（ubuntu，无 GPU），
  Windows 冒烟为 `continue-on-error`。
- **徽章**：README 顶部的 CI 徽章是静态徽章，不依赖仓库地址；如需真实的 Actions 徽章，
  可把它替换为：
  `https://github.com/<用户名>/asr-transcriber/actions/workflows/ci.yml/badge.svg`。
- 若使用 SSH：`git remote set-url origin git@github.com:<用户名>/asr-transcriber.git`。

## License

[MIT](LICENSE)
