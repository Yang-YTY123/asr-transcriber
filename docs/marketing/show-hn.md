# Show HN 发帖稿

**Title（按要求固定）：**

> Show HN: ASR Transcriber – offline speech-to-text for Windows, Qwen3-ASR + Whisper, one-click setup

**Body:**

ASR Transcriber is a Windows desktop app that turns audio and video files into text and SRT subtitles locally. You drag in an mp4/mkv/mp3/wav, and it extracts the audio, runs speech recognition on your GPU (or CPU), optionally aligns word/line timestamps, and writes a txt plus an srt next to your chosen output folder. Nothing is uploaded.

The interesting part is the plumbing. The transcription pipeline (decode → VAD chunking → ASR → forced alignment → cleanup → write) is engine-agnostic: engines only advertise `capabilities()` and implement `transcribe(audio, lang)`. Qwen3-ASR 1.7B is the default because it handles Chinese and Chinese/English code-switching well; faster-whisper large-v3-turbo and large-v3 are bundled as first-class alternatives. Timestamps are produced by a separately registered aligner role (Qwen3-ForcedAligner-0.6B), so an engine without native timestamps still gets a proper SRT. On a fresh Windows machine, `start.bat` bootstraps uv, a managed Python 3.12, PyTorch cu128, ffmpeg and the models unattended — measured 362 s on a clean VM-like run, no command line.

Demo (27 s, 2× speed):

https://raw.githubusercontent.com/Yang-YTY123/asr-transcriber/main/docs/screenshots/demo.gif

Code and bilingual README (English / 中文):

https://github.com/Yang-YTY123/asr-transcriber

Measured on a 76 s Chinese clip, Qwen3-ASR 1.7B: CER 1.58%, RTF 0.39 on an RTX 5070 Ti Laptop. It is Windows-first, CPU works but is slower, and there is no speaker diarization yet; the README lists nine known limitations rather than hiding them. MIT licensed.

I'm a second-year undergraduate and built this with AI assistance. I'd especially value feedback on the engine adapter interface and on what would make the first-run setup less intimidating. If the project is useful to you, a star helps other people find it.

---

## 作者附言（发完帖后作为第一条评论）

Thanks for the questions I expect to come up:

**Is anything uploaded?** No. Decoding, inference, alignment and file writing all happen locally. The only network access is the first run, which downloads Python/PyTorch/ffmpeg/models from PyPI, GitHub and Hugging Face mirrors; after that you can run it offline. The app has no telemetry.

**Why is the download only ~1 MB?** The release zip contains source and launchers, not the runtime. Python, PyTorch and ~9 GB of model weights are fetched on first launch. That keeps the download usable on slow connections, but it does mean the first run takes minutes and needs network.

**Why bundle two engines instead of one?** Qwen3-ASR is better for Chinese and code-switching in my tests; Whisper is more familiar and has native timestamps and broader language coverage. The framework treats them the same, so users can pick per file without reinstalling anything.

**Why Windows-only?** That's where the target users are for this tool, and the bootstrap (ffmpeg, CUDA wheels, tray-less UI) is Windows-specific. The pipeline itself is portable; macOS/Linux packaging is on the roadmap but not validated.

**What's missing?** Speaker diarization, real-time microphone input, subtitle burning, and a lighter CPU path. The 1.58% CER is on one 76 s clip, not a benchmark suite — treat it as a signal, not a claim.
