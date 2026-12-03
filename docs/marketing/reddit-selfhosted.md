# r/selfhosted 发帖稿

**Title:**

> ASR Transcriber: a local-first Windows desktop app for offline audio/video transcription (not a server — being upfront)

**Body:**

I've been looking for a way to transcribe meeting recordings and lecture videos without sending them to a SaaS endpoint. The self-hosted options I found were mostly server stacks (Whisper + API + frontend), which is more moving parts than I need for a laptop workflow. So I built a desktop app instead, and I want to be explicit about that: **this is not a self-hosted service, it's a local desktop app**. If you want a server other devices can hit, this isn't it.

What it is: a Windows app that takes an audio/video file, runs ASR locally (Qwen3-ASR 1.7B by default, faster-whisper large-v3-turbo / large-v3 as alternatives), aligns timestamps locally, and writes txt + srt next to the file. No account, no telemetry, no upload. The only network access is the first-run download of runtime + models (~9 GB); after that it works with the network unplugged.

Demo (27 s, 2× speed): https://raw.githubusercontent.com/Yang-YTY123/asr-transcriber/main/docs/screenshots/demo.gif

Repo: https://github.com/Yang-YTY123/asr-transcriber

Why local-first matters here: recordings often contain things people didn't intend to publish — internal meetings, doctor's appointments, class discussions. Keeping the audio on the machine is the simplest privacy guarantee. The app has no cloud fallback and no "improve our models" upload path.

Practical details:

- Windows 10/11, Python and ffmpeg are handled by the launcher; first run installs everything unattended (measured 362 s on a clean setup, dominated by the ~2.6 GB PyTorch wheel).
- GPU strongly recommended (FP16); CPU int8 works but is much slower.
- Tested on a 76 s Chinese clip: CER 1.58%, RTF 0.39; a 225 s video produces 39 SRT cues.
- Bilingual UI (Chinese/English), MIT licensed.

Limitations I'd rather state than hide: no speaker diarization, no real-time microphone/streaming, no subtitle burning, Windows-only for now, and long files are chunked at 30 s which can occasionally duplicate a character at chunk boundaries. It's not a replacement for a proper self-hosted pipeline with a queue and multi-user API — it's the "one person, one laptop, sensitive recordings" case.

Background: I'm a second-year undergraduate and built this with AI assistance. If you run something similar in a homelab, I'd be curious whether a headless/CLI mode would make it useful to you. And if the project is handy, a star helps others find it.

**发帖备注：** 标题里主动澄清“不是 server”，避免被喷标题党；正文不要提“self-hosted”作为卖点，只描述 local-first。
