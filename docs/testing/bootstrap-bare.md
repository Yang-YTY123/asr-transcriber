# 裸机自举实测（Windows 11 / 无 Python / 无 uv / 无 ffmpeg）

这份记录验证 `start.bat → scripts/bootstrap.ps1` 在“出厂系统”上的行为：不依赖系统已装
Python、uv 或 ffmpeg，环境全部下载到项目内 `.tools/`，不弹 UAC、不写系统目录。

## 测试环境

| 项目 | 值 |
| --- | --- |
| 系统 | Windows 11（本机） |
| 预置条件 | 删除 `.venv` 与 `.tools`（全新空目录）；`PATH` 只保留 `C:\Windows\system32;C:\Windows;...WindowsPowerShell\v1.0` |
| 屏蔽系统 Python | `ASR_BOOTSTRAP_IGNORE_SYSTEM_PYTHON=1`（强制走 uv 下载的独立解释器） |
| 强制便携 ffmpeg | `ASR_FORCE_FFMPEG_PORTABLE=1` |
| Python 来源限制 | `UV_PYTHON_PREFERENCE=only-managed`（不使用系统 Python） |
| 网络 | 国内网络；GitHub 直连可用，PyTorch 官方 CDN 约 8~17 MB/s，PyPI 走清华镜像 |

## 命令

```powershell
$env:PATH = "C:\Windows\system32;C:\Windows;C:\Windows\System32\WindowsPowerShell\v1.0"
$env:ASR_BOOTSTRAP_IGNORE_SYSTEM_PYTHON = "1"
$env:UV_PYTHON_PREFERENCE = "only-managed"
$env:ASR_FORCE_FFMPEG_PORTABLE = "1"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -NoLaunch
```

## 实测步骤与耗时（单次连续运行）

| 步骤 | 产物 | 耗时 |
| --- | --- | ---: |
| 下载 uv 独立二进制 | `.tools\uv.exe`（32.9 MB） | 16.3 s |
| uv 下载 CPython 3.12.16 并建 venv | `.tools\pythons\cpython-3.12-windows-x86_64-none`、`.venv` | 105.4 s |
| 下载并解压 PyTorch 2.11.0+cu128 | `.venv\Lib\site-packages\torch`（2.75 GB wheel） | 213.8 s |
| `uv sync` 其余依赖 | `.venv`（PySide6、qwen-asr、faster-whisper…） | 8.6 s |
| 便携 ffmpeg（PyPI `imageio-ffmpeg` 轮子） | `.tools\ffmpeg\bin\ffmpeg.exe`（9.0.2） | 4.6 s |
| 预检（PySide6 / torch CUDA / ffmpeg） | 日志输出 | 13.3 s |
| **合计** | | **362.2 s（约 6 分钟）** |

预检输出：

```text
torch 2.11.0+cu128 cuda True
ffmpeg version 9.0.2-essentials_build-www.gyan.dev
```

## 产物验证

```text
> .venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
2.11.0+cu128 12.8 True

> .venv\Scripts\python.exe -m asr_transcriber --self-check --deep
...
[OK] PyTorch / CUDA
      torch 2.11.0+cu128（CUDA 12.8）
      GPU：NVIDIA GeForce RTX 5070 Ti Laptop GPU · 11.9 GB · FP16
环境检查全部通过
```

## 遇到并修掉的问题（都已进 bootstrap）

1. **uv 解压 2.6 GB 的 torch wheel 会卡死**（site-packages 长时间为 0 字节）。改为绕过 uv：
   直接下载 wheel，用 Windows 自带 `tar.exe` 解压进 `.venv\Lib\site-packages`，再 `uv sync`。
2. **PowerShell 读脚本需要 UTF-8 BOM**：无 BOM 时 Windows PowerShell 5.1 按 ANSI 解析，
   中文注释会导致语法错误；仓库里的 `bootstrap.ps1` 固定保存为 UTF-8 BOM + CRLF。
3. **curl 对 download.pytorch.org 的 HTTP/2 全量请求会挂起**（0 字节、长时间无响应），
   换成 .NET `HttpClient` 流式下载（HTTP/1.1 + Range 断点续传），并把官方 CDN 失败后的
   SJTU / 阿里云镜像作为回退。
4. **PyPI 镜像拒绝无 User-Agent 的请求**（403）：`HttpClient` 增加 UA 后正常。
5. **ffmpeg 整包下载太慢**（gyan ~9–20 KB/s、GitHub 镜像 ~80–200 KB/s）：
   改为从 PyPI 下载 `imageio-ffmpeg` 轮子并解出 `ffmpeg.exe`（4.6 s），winget/压缩包保留为回退。

## 结论

从“无 Python、无 uv、无 ffmpeg”的 Windows 11 出发，双击启动入口可以自动完成全部环境准备，
耗时约 6 分钟（主要花在 2.75 GB 的 PyTorch 下载），无需命令行、无需管理员权限；
首次转写还会另外下载模型权重（约 6 GB，见 README 说明）。
