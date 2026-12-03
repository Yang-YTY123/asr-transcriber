# LinuxDo 发帖稿

**标题：**

> 做了个 Windows 离线转写工具，聊聊为什么默认 Qwen3-ASR、以及裸机自举踩的坑

**正文：**

起因很普通：网课和组会录音要整理成文字，在线服务要么限时长，要么得把录音传上去。于是写了个桌面工具 **ASR Transcriber**，现在 v0.1.1，开源在 https://github.com/Yang-YTY123/asr-transcriber

演示（27 秒，2 倍速）：

https://raw.githubusercontent.com/Yang-YTY123/asr-transcriber/main/docs/screenshots/demo.gif

它不是“又一个 Whisper GUI”，几个技术决策我想单独说说，也欢迎拍砖。

**1. 为什么默认 Qwen3-ASR 1.7B**

我的使用场景里中文占大头，而且经常中英混说（“这个 API 的 latency 再看一下”）。Whisper 对中文专有名词和数字的 ITN 有时会飘，Qwen3-ASR 在自测的 76 秒样本上 CER 1.58%，数字、日期、金额、电话号码基本全对，英文词也能保留。代价是它没有原生时间戳，需要额外的 ForcedAligner 模型，首启下载更大。所以它做默认，但 faster-whisper large-v3-turbo / large-v3 是同一下拉框里的一等公民，不是“兼容选项”。

**2. 管道和引擎解耦**

管道是 decode → VAD 切块 → ASR → 对齐 → 清洗 → 写文件，每个阶段独立；引擎只实现 `capabilities()` 和 `transcribe(audio, lang)`。GUI 不认模型名，只读 capabilities 决定“时间戳开关是否可用、要不要自动挂对齐器”。新增同家族模型是配置项（`engines.local.json`），新增家族才需要写适配器——适配器按家族写，不按型号写，所以 Qwen3-ASR 0.6B/1.7B/以后的新型号不用改代码。

对齐器是独立角色，不绑定 ASR 引擎：输入音频 + 任意文本，输出时间轴。Whisper 有原生时间戳就直接用，Qwen 走 ForcedAligner，两条路都能出 SRT。

**3. 裸机自举：最麻烦的不是代码**

目标是一台没 Python、没 uv、没 ffmpeg 的 Windows，双击 `start.bat` 就能用。踩的坑：

- **uv 解压 2.6 GB 的 PyTorch wheel 会卡死**（不是慢，是十几分钟 site-packages 还是 0 字节）。最后改成从 pytorch 源下载 wheel，用 Windows 自带的 bsdtar 直接解到 venv，再 `uv sync` 装其余包。
- **GitHub 直连不稳**：uv 和 Python 的下载走 GitHub Release，最后用 ghproxy 镜像 + 失败回退；`curl` 走 HTTP/2 全量下载会挂起，换 .NET HttpClient 的 HTTP/1.1 流式下载才稳定。
- **ffmpeg 镜像太慢**：gyan.dev 9–20 KB/s、GitHub 镜像 80–200 KB/s，119 MB 要下半小时。最后从国内 PyPI 下 `imageio-ffmpeg` 的 wheel（38 MB，2 秒），解出 ffmpeg.exe 放进 `.tools\ffmpeg`，注入当前进程 PATH，不弹 UAC 也不用重启。
- **PowerShell 5.1 按 ANSI 读无 BOM 的 .ps1**，中文直接乱码报语法错；脚本必须 UTF-8 BOM + CRLF。

现在干净环境实测：uv 16 s、CPython 105 s、torch 214 s、sync 9 s、ffmpeg 5 s、预检 13 s，合计 **362 秒**，全程无交互。

**4. 一些取舍**

30 秒切片 + VAD 静音点，是为了进度可见和显存可控；12 秒切片进度更顺，但 CER 会升到 2.53%，还有块边界重复字，所以按准确率优先。对齐器缺失时退化成估算时间轴，SRT 仍然能出，但会标注 `estimated`。Windows-only 是现实选择，管道本身是跨平台的。

目前明确没有：说话人分离、实时麦克风、字幕烧录，README 里列了 9 条限制，不藏着。

我是大二学生，这个项目是在 AI 辅助下完成的；架构文档和取舍都写在仓库里。如果它对你的场景有用，点个 star 能让更多人搜到；如果哪里设计得不对，欢迎直接回帖，我会认真改。

**发帖备注：** LinuxDo 偏技术讨论，正文保持“决策 + 踩坑”结构；不要放下载引导，仓库链接放一次即可。
