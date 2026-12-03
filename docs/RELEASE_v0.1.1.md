# v0.1.1 — 中英双语界面、自定义模型与真正的裸机自举

> **源码包约 1 MB 是正常的，不是没打包完。** 包里只有源码和启动脚本；Python、PyTorch、ffmpeg
> 与模型权重都不在包内，首次双击 `启动 ASR Transcriber.bat` 会自动下载（仅第一次，约 9 GB）。

## 这一版做了什么

### 双击就能从零装好（裸机实测）

出厂 Windows 11、没有 Python、没有 uv、没有 ffmpeg，双击启动脚本后全自动完成：
下载 uv 独立二进制 → 由 uv 准备 Python 3.12 → 下载 PyTorch CUDA 运行时 → 安装依赖 →
下载便携 ffmpeg 并注入当前进程 PATH → 打开界面。

实测准备运行时 **362 秒**（约 6 分钟，取决于网速），全程无命令行、无管理员权限、不弹 UAC。
详细记录见 [docs/testing/bootstrap-bare.md](docs/testing/bootstrap-bare.md)。

### 中英双语界面

- 首次启动跟随 Windows 显示语言：简体/繁体中文 → 中文，其他 → English；
- 标题栏按钮随时切换（英文界面显示「切换为中文」，中文界面显示 "Switch to English"）；
- 369 条文案统一收进 `src/asr_transcriber/locales/en.json`，漏配回退中文，不崩溃、不空白；
- 切换不丢任务队列，正在排队的任务继续跑。

### 模型自由：列表之外的模型也能加

- 引擎下拉框旁新增「添加模型」：粘贴 Hugging Face repo id，或选择本地模型文件夹；
- 同家族模型添加后**立即出现在下拉框**，无需重启、无需改配置文件；
- 本地目录直接加载，跳过下载；
- 缺依赖走 extras 补装提示；无效配置以「配置无效：原因」禁用展示，不会静默消失；
- 全新架构会明确提示需要扩展适配器，而不是假装成功。

### 双引擎，一键切换

默认 Qwen3-ASR-1.7B（中文/中英混说实测 CER 1.58%），同时内置 faster-whisper
large-v3-turbo / large-v3；想要 Qwen 的准确率还是 Whisper 的熟悉度，下拉框点一下即可。

### 其他

- README 中英双版补全模型自由、上手路径、双引擎、维护承诺与全球用户定位；
- 修复未知架构自定义模型的提示文案，补英文翻译；
- 截图更新为当前界面（语言切换按钮、添加模型入口）。

## 安装

1. 下载 `asr-transcriber-0.1.1-source.zip` 并解压；
2. 双击 `启动 ASR Transcriber.bat`（或 `start.bat`），等首次准备完成；
3. 把音频/视频拖进窗口，任务变绿后点击预览、复制或打开文件。

系统要求：Windows 10/11 x64；建议 NVIDIA 8 GB 显存以上；无显卡会切 int8 CPU（较慢）。

## 校验

```text
SHA256   FE81B264D2A742E4EC33CAC9AD091BB8A49311D87486C2C1FFE9F869FA67378C
文件大小  1,228,513 字节
```

下载后可在 PowerShell 里核对：

```powershell
Get-FileHash .\asr-transcriber-0.1.1-source.zip -Algorithm SHA256
```

包内 `pyproject.toml` 与 `asr_transcriber.__version__` 均为 `0.1.1`。

完整变更：[v0.1.0...v0.1.1](https://github.com/Yang-YTY123/asr-transcriber/compare/v0.1.0...v0.1.1)
