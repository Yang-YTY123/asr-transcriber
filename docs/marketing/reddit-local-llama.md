# r/LocalLLaMA 发帖稿

**Title:**

> I built a Windows GUI that runs Qwen3-ASR 1.7B and Whisper locally for file transcription (CER 1.58% on a Chinese test clip)

**Body:**

I wanted a local transcription tool that didn't make me choose between "good Chinese accuracy" and "a model I already know". So I built **ASR Transcriber**: a Windows desktop app where the pipeline is engine-agnostic and Qwen3-ASR 1.7B is the default, with faster-whisper large-v3-turbo / large-v3 as first-class alternatives in the same dropdown.

What it does: drag an mp4/mkv/mp3/wav in, it extracts 16 kHz mono audio, chunks at silence points (30 s on GPU), runs ASR, optionally aligns timestamps with Qwen3-ForcedAligner-0.6B, then writes `.txt` + `.srt`. Everything is local; the only network use is the one-time model/runtime download.

Demo (27 s, 2× speed): https://raw.githubusercontent.com/Yang-YTY123/asr-transcriber/main/docs/screenshots/demo.gif

Repo + bilingual README: https://github.com/Yang-YTY123/asr-transcriber

A few numbers from my own testing, not a benchmark suite:

- 76 s Chinese clip (dates, numbers, tongue twisters, some English code-switching): **CER 1.58%**, RTF 0.39 on an RTX 5070 Ti Laptop (12 GB, sm_120).
- Video path: same clip inside an mp4, 364 chars, CER 2.53%, SRT with 11 cues.
- 225 s video: 9 chunks, 30 s each, SRT with 39 cues; progress updates every 4–12 s.
- Fresh Windows bootstrap: uv + managed Python 3.12 + PyTorch cu128 + models in **362 s**, unattended, no command line.

Things I'm unsure about and would like feedback on:

1. **Chunk length trade-off.** 12 s chunks give smoother progress but CER rose from 1.58% to 2.53% and introduced boundary repeats ("房间。\n间"). I settled on 30 s GPU / 15 s CPU. Is there a better VAD-based strategy for long files, short of a streaming model?
2. **Alignment.** Qwen3-ASR has no native timestamps, so SRT depends on the forced aligner. It works, but it's a second model and a second failure mode. Would you rather have estimated timestamps and a smaller install?
3. **English-only content.** Whisper is clearly the more natural choice there; should the app auto-pick the engine by detected language, or keep the choice explicit?

Known limitations, so nobody is surprised: Windows-first, no speaker diarization, no real-time mic, ~9 GB first-run download, CPU mode works but is slow, and punctuation for English context stays half-width.

I'm a second-year undergraduate and this was built with AI assistance — the architecture and the trade-offs are documented in the repo. If the project is useful, a star helps other people find it; if something is wrong, tell me and I'll fix it.

**发帖备注：** r/LocalLLaMA 偏好技术细节与数字；不要贴购买/推广链接；flair 选 Discussion 或 Project。
