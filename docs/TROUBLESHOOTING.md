# 疑难排查

按"症状 → 原因 → 处理"组织。日志在 `%APPDATA%\asr-transcriber\logs\`，界面右上角"日志"可直接查看。
所有命令都在仓库根目录执行，`<repo>` 代指你解压/克隆的位置。

## 1. 双击脚本一闪而过 / 提示找不到 Python 3.12

脚本用 `py -3.12` 定位解释器（系统里 MSYS2 等自带的 `python` 可能不是 3.12）。

```powershell
py -0p                 # 看已安装版本
py install 3.12        # 没有就装一个
```

装好后重新双击 `启动 ASR Transcriber.bat`。

## 2. 自检提示 ffmpeg 不可用

`ffmpeg` 和 `ffprobe` 必须在 `PATH` 里。自检对话框提供"安装 ffmpeg"（winget `Gyan.FFmpeg`）；
也可以手动下载后把 `bin` 目录加入 `PATH`，然后点"重新检测"。

## 3. `uv sync` 卡在解压 PyTorch（CPU 占用很低，`.venv` 一直很小）

现象：卡在 `torch` 的 2.6 GB 轮子解压阶段，临时目录出现 `.tmp*`，几分钟没有新文件写入。
这是 uv 在个别 Windows 机器上解压超大 wheel 的病态行为，换网络/清缓存通常无效。

绕过方式（一条命令装好 torch，再让 uv 装其余包）：

```powershell
# 1) 直接下载与 uv.lock 一致的轮子（版本见 uv.lock 里的 torch 条目）
curl.exe -L --fail --retry 5 -C - -o .tools\wheels\torch.whl `
  https://download.pytorch.org/whl/cu128/torch-2.11.0%2Bcu128-cp312-cp312-win_amd64.whl
curl.exe -L --fail --retry 5 -C - -o .tools\wheels\torchaudio.whl `
  https://download.pytorch.org/whl/cu128/torchaudio-2.11.0%2Bcu128-cp312-cp312-win_amd64.whl

# 2) 用 Windows 自带的 bsdtar 解压进虚拟环境（保留 dist-info）
tar -xf .tools\wheels\torch.whl -C .venv\Lib\site-packages
tar -xf .tools\wheels\torchaudio.whl -C .venv\Lib\site-packages

# 3) 让 uv 安装其余依赖（不要加 --no-install-package torch，否则 torch 会被当成多余包删掉）
uv sync --extra qwen --extra whisper --extra vad --extra dev

# 4) 验证
.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
```

## 4. faster-whisper 报 `unexpected keyword argument 'metadata_errors'`

faster-whisper 1.2.x 依赖 PyAV 的 `metadata_errors` 参数，而 PyAV 17+ 移除了它。项目已在
`pyproject.toml` 里把 whisper extra 约束为 `av>=12,<17`；如果你手动装过新版本，执行：

```powershell
uv pip install "av==16.1.0" --python .venv\Scripts\python.exe
```

## 5. 模型下载失败：429 / 连接中断

hf-mirror 的 API 有频率限制，`snapshot_download` 可能返回 429。软件会自动退化为直链下载
（`https://hf-mirror.com/<repo>/resolve/main/<file>`，支持断点续传）。也可以强制直链：

```powershell
$env:ASR_FORCE_DIRECT = "1"
uv run python -m asr_transcriber --self-check --deep
```

下载完成后权重会做 sha256 校验，损坏的会自动重下。

## 6. 首次启动很久没有界面

首次要准备虚拟环境、装约 320 个包、下载约 9 GB 模型。启动脚本会在控制台打印进度；界面出现后，
首次自检还会校验权重。之后启动通常几秒钟。

## 7. 没有收到 Windows 通知

通知走系统 Toast，需要：系统通知未关闭、专注助手/勿扰模式未开启、应用有通知权限。
通知失败不影响转录，任务行仍会变绿并可在预览面板查看。

## 8. 显存不足 / `CUDA out of memory`

- 换更小的引擎：Qwen3-ASR-0.6B，或 faster-whisper large-v3-turbo。
- 关闭其他占用显存的程序；设置里把设备改为 `cpu`（会明显变慢）。
- 1.7B FP16 推理本身约 3.5–4 GB，但首次加载与对齐模型会叠加占用；12 GB 显卡可稳定运行。

## 9. 输出目录没有文件 / 提示无法写入

检查设置里的输出目录是否存在、是否有写权限；OneDrive 同步目录偶尔会锁文件。可在设置里换一个本地目录。
历史记录不依赖输出文件，文件被移走也能从快照重新导出。

## 10. 其他问题

在界面"日志"里复制最近日志，或在命令行运行：

```powershell
uv run python -m asr_transcriber --self-check --deep
```

自检会输出 ffmpeg、Python、torch/CUDA、依赖、权重、输出目录的逐项结果，便于定位。
