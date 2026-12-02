# ASR Transcriber v0.1.0

首个可用版本：Windows 桌面端、离线、拖拽即用的音视频转写工具。

> **源码包约 1 MB 是正常的，不是没打包完。** 压缩包只含源码、脚本与文档；依赖、PyTorch 和模型权重
> 由双击启动脚本在首次运行时自动安装下载（约 9 GB，仅一次），无需命令行。

## 亮点

- **默认 Qwen3-ASR-1.7B**，中英日与中英混说准确率高；可一键切换 Qwen3-ASR-0.6B /
  faster-whisper large-v3-turbo / large-v3。
- **引擎无关的管道**：抽轨 → VAD 切块 → 识别 → 对齐 → 清洗 → 写盘，换模型不改框架。
- **真实进度**：按 VAD 切片逐块推进"已处理 mm:ss / 总 mm:ss"，空窗期有脉动提示。
- **时间轴与 SRT**：Qwen3-ForcedAligner-0.6B 作为独立 aligner 角色，给任意文本打轴。
- **桌面体验**：多文件拖入、五色任务状态、完成通知、预览面板、可折叠历史侧栏、全文快照重导出、
  一键清空/删除文件/重命名。
- **一键环境**：双击启动脚本自动建 venv、装依赖、探测 GPU、校验模型 sha256；首次自检带一键修复。

## 安装（Windows 10/11 x64）

1. 下载 `asr-transcriber-0.1.0-source.zip` 并解压到任意目录（路径不要含特殊字符）。
2. 确保已安装 **Python 3.12**（`py -3.12 --version` 可用）与 **ffmpeg**（在 PATH 中）。
   缺失时启动脚本和自检会提示安装方式。
3. 双击 `启动 ASR Transcriber.bat`。首次运行会创建 `.venv`、下载依赖与模型（约 9 GB，
   默认走 hf-mirror 国内镜像），完成后自动打开界面。
4. 把音视频拖进窗口，等待任务变绿；输出默认写到 `%USERPROFILE%\Documents\ASR 转录结果`。

## 系统要求

- Windows 10/11 64 位；Python 3.12；ffmpeg 在 PATH。
- NVIDIA GPU 建议 8 GB 显存以上（无需 CUDA Toolkit，PyTorch cu128 自带运行时）。
- 无 GPU 时自动 int8 CPU 模式，可运行但明显更慢。
- 磁盘约 9–10 GB。

## 已知限制

- 无说话人分离；Qwen3-ASR 无原生时间戳，依赖对齐模型。
- 长音频按 30 秒切片，块边界可能出现重复字。
- 仅验证 Windows；Linux/macOS 未发布验证。
- 首次下载约 9 GB，受网络影响。

## 验证

- 单元/集成测试 54 passed, 2 skipped；GUI 冒烟 2 passed。
- 真实模型 E2E：音频 CER 1.58%、关键内容 22/22、RTF 0.390；视频 2.53%、20/22、RTF 0.289。
- 3 分 45 秒视频进度取证：转录阶段每 4–12 秒真实推进，直至 100%。
- 详见仓库 `docs/testing/`。

完整说明、架构与排障见仓库 README 与 `docs/`。
