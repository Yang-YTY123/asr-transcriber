**English** | [简体中文](README.md)

# ASR Transcriber

**Drop in audio or video, get text back.** A local, offline Whisper GUI and Qwen3-ASR desktop app for
Windows — one-click switch between the two engines, strong Chinese/English code-switching, accurate
subtitles and a model-agnostic pipeline.

**Project site:** <https://yang-yty123.github.io/asr-transcriber/?lang=en>

> **The download is only ~1 MB — that is the complete package, not a partial upload.** It ships the
> source and launcher scripts only: small and quick to download even on a slow connection. Python,
> PyTorch and model weights are fetched automatically on first double-click (~9 GB, one time), with no
> command line involved.

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/badge/release-v0.1.1-2ea44f.svg)](../../releases)
[![Python](https://img.shields.io/badge/python-3.12-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D4.svg)](#requirements-and-limits)

![Demo: drop a video, watch real progress, read the subtitles — 2× speed](docs/screenshots/demo.gif)

| English UI | 中文界面 |
| --- | --- |
| ![English UI: drop zone, task list, preview pane, history sidebar](docs/screenshots/main-window-en.png) | ![主界面：拖拽区、任务列表、转录预览、历史侧栏](docs/screenshots/main-window.png) |

![A running task: real processed / total time and stage progress](docs/screenshots/transcribing.png)

## What it is

ASR Transcriber is a drag-and-drop Windows desktop app for offline speech-to-text and subtitle
generation. Drop `mp4 / mkv / mov / avi / mp3 / wav / m4a / flac / aac / ogg` into the window and it
extracts the audio, chunks it on silence, transcribes, aligns timestamps and writes `txt` (and optional
`srt`) to the folder you choose. It is a Whisper GUI and a Qwen3-ASR front end in one — one-click switch
between Qwen3-ASR and faster-whisper (large-v3-turbo / large-v3), fully local: no account, no upload,
no command line.

It targets three concrete problems:

- **Chinese and code-switched speech.** The default engine is Qwen3-ASR-1.7B, which handles Mandarin,
  English, Japanese and mid-sentence language switching noticeably better than generic Whisper setups.
  Numbers, dates, amounts and phone numbers are rendered in natural spoken form.
- **Model churn without framework churn.** Pipeline, GUI, progress, history and SRT are independent of
  any model. Switching engines is a config change; a new model in an existing family is zero code.
- **No environment archaeology.** Double-click the launcher: it creates the virtualenv, installs
  dependencies, detects the GPU, verifies model checksums and opens a first-run self-check with one-click
  fixes for ffmpeg, CUDA/torch, missing packages and corrupt weights.

## Looking for something like this?

If any of these sounds familiar, this project is probably for you:

- Looking for an offline Whisper GUI that runs locally on Windows?
- Tired of uploading recordings to the cloud just to get a transcript?
- Want automatic subtitles for a video without learning ffmpeg first?

## Features

| | |
|---|---|
| **Double-click ready** | No Python, uv or ffmpeg required: the launcher downloads everything and opens the app; only the first run waits for ~9 GB of downloads (~6 min for the runtime on a clean machine, depending on your connection) |
| **Engine-agnostic pipeline** | decode → VAD chunking → ASR → alignment → cleanup → write; each stage is replaceable, and the GUI only talks to `capabilities()` / `transcribe()` |
| **Two engines, one click** | Qwen3-ASR-1.7B by default (CER 1.58% on Chinese and code-switched audio), with faster-whisper large-v3-turbo / large-v3 built in. Pick accuracy or familiarity from one dropdown |
| **Any model you want** | Four presets, plus paste a Hugging Face repo or pick a local folder — the model appears instantly. Adapters absorb framework differences, so switching costs nothing |
| **Code-switching** | Chinese/English turns inside one sentence are preserved instead of being translated or dropped |
| **Drag & drop** | Multiple files per drop, automatic queueing, video/audio unified with automatic audio extraction |
| **Honest progress** | "processed mm:ss / total mm:ss" derived from real chunk completions, plus a pulse indicator while a stage has no finer-grained signal |
| **Timestamps & SRT** | Qwen3-ForcedAligner-0.6B is registered as an `aligner` role, so any engine's text can be aligned; SRT is segmented by punctuation/length/duration |
| **History & snapshots** | Full text and SRT snapshots let you re-export after files were moved or deleted; rename, delete record, delete files |
| **One-click self-check** | ffmpeg, torch/CUDA, extras, sha256 of weights and output folder are verified with repairs |
| **Fully offline** | Transcription never goes online; only the first environment/model download touches the network (PyPI mirrors, hf-mirror). Audio, text and logs stay local |
| **English / Chinese UI** | Follows the Windows display language on first launch (Chinese→中文, otherwise English); a header button switches any time, with one shared catalog and safe fallback |

If this project helps you, a **Star** helps more people find it.

## Double-click to run (first run downloads ~9 GB)

1. **Get the code**: `git clone https://github.com/Yang-YTY123/asr-transcriber.git`, or download
   `asr-transcriber-0.1.1-source.zip` from [Releases](../../releases) and extract it.
2. **Double-click** `启动 ASR Transcriber.bat` (or `start.bat`). The script prepares everything:
   downloads uv (falling back to a mirror), lets uv fetch a private Python 3.12, downloads the PyTorch
   CUDA runtime, installs the pinned dependencies, downloads portable ffmpeg and injects it into PATH,
   then opens the app. No command line, no preinstalled Python or ffmpeg.
3. **Drop a file** and wait for the row to turn green. Click it to preview, copy, open or reveal the output.

> The first run downloads PyTorch and model weights (about 9 GB, mirrored by default). After that,
> transcription is fully offline and later launches reuse the environment (usually a few seconds).
> Details and troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Requirements and limits

| Item | Requirement |
|---|---|
| OS | Windows 10/11 x64 (primary); Linux/macOS should work but is not release-tested |
| Python | Not required: the launcher downloads uv, which provisions a private Python 3.12; an existing `py -3.12` is reused as a faster path |
| ffmpeg | Not required: a portable build is downloaded to `.tools\ffmpeg` and injected into the current process PATH (no UAC, no restart); a system ffmpeg on `PATH` is preferred when present |
| GPU | NVIDIA GPU, 8 GB VRAM recommended (validated on a 12 GB RTX 5070 Ti Laptop). No CUDA Toolkit needed — the cu128 PyTorch wheels bundle the runtime |
| CPU fallback | Automatic int8 CPU mode when no GPU is available; works but is markedly slower (around real time or slower) and the UI warns you |
| Disk | ~9–10 GB for dependencies and weights; 15 GB headroom recommended |
| Network | Required only for the first dependency/model download |

**Limits**: no speaker diarization; Qwen3-ASR has no native word timestamps, so alignment comes from the
ForcedAligner model (fallback: estimated, sentence-level timing); long audio is chunked at 30 s, so words at
chunk boundaries can repeat; CPU mode is slow; no live microphone transcription.

## Screens

| Transcribing: real progress and stage status | Done: preview, copy, open |
|---|---|
| ![Transcribing](docs/screenshots/transcribing.png) | ![Preview pane](docs/screenshots/preview-panel.png) |

- Five task states: queued (grey) → preprocessing (blue) → transcribing (blue + progress) → done (green) /
  failed (red).
- Click a finished row to open the preview: full text, language, character count, duration, elapsed time,
  engine, plus copy / open file / reveal in folder.
- The history sidebar collapses; long file names wrap to two lines with an expand/collapse toggle. Right-click
  to preview, locate, re-run, delete the record, delete files + record, or rename; the trash button clears
  all history with an option to delete output files too.

## How it differs

| | ASR Transcriber | Buzz | WhisperDesktop | Online editors |
|---|---|---|---|---|
| Default model | Qwen3-ASR-1.7B (switchable to faster-whisper) | Whisper family | whisper.cpp | Closed cloud |
| Code-switching | Native, terminology preserved | Whisper-dependent, drifts | Same | Usually single-language |
| Engine extensibility | Family adapters + `capabilities()`; same-family models need zero code | Whisper family only | whisper.cpp only | None |
| Timestamps | Independent aligner role, not tied to the ASR engine | Whisper timestamps | Native timestamps | Cloud |
| Setup effort | Double-click, self-check, one-click dependency repair | Model selection / CLI experience | Manual model + config | Sign-in and upload |
| Privacy | Fully local | Local | Local | Audio leaves your machine |

## Model freedom: changing models should not be a project

That is where this app started. Speech models ship new generations every few months: so today Qwen3-ASR
is stronger on Chinese, tomorrow some new open model may lead. If every switch meant reinstalling an
environment, editing code and re-adapting the UI, most people would simply never switch.

ASR Transcriber separates the model from the framework: pipeline, UI, progress, history and subtitles are
model-independent, and engine differences are absorbed by adapters. For you, switching is one click in a
dropdown — Qwen3-ASR-1.7B, Qwen3-ASR-0.6B, faster-whisper large-v3-turbo and large-v3 are presets; any
other model can be added by pasting a Hugging Face repo or choosing a local folder, and it shows up
immediately. No restart, no config editing, no command line.

You never need to know what an adapter or `capabilities()` is, or install a separate environment per
model. Try a new model, switch back if it is not better — the cost is a single click.

## From download to subtitles in four clicks

1. Download the ~1 MB package (yes, 1 MB — it is the installer and source, not the models).
2. Extract it and double-click `启动 ASR Transcriber.bat` (or `start.bat`).
3. Let it prepare Python, PyTorch, ffmpeg and the models (first run only, ~9 GB depending on your link).
4. Drop an audio or video file, wait for the row to turn green, and copy or open the result.

No command line, no “install Visual Studio first”, no PATH editing. Transcription runs fully offline, so
it keeps working without a network. The UI is bilingual and follows the system language, switchable at any
time. The dark UI, task queue, honest progress and history snapshots are not decoration: they are there so
you can queue a dozen files and not babysit them or lose results.

## Two engines: Qwen accuracy, Whisper familiarity

Qwen3-ASR-1.7B is the default because it is clearly more accurate than Whisper-family setups on Chinese
and code-switched audio (CER 1.58% in our test). But the Whisper ecosystem should not be thrown away:
faster-whisper is fully built in, with large-v3-turbo and large-v3 one click away — timestamps, language
options and model caching all work as expected.

Want Qwen’s Chinese accuracy, or Whisper’s familiarity and multilingual coverage? One dropdown. The
adapter layer absorbs the differences between the two frameworks, so the switch costs nothing. Both are
first-class engines, not an afterthought.

## A tool for users worldwide

This is not a tool only for Chinese users, nor only for English users — neither side has to accommodate
the other’s language. The UI follows the system language and can be switched at any time; the Chinese and
English READMEs are equivalent; and the engines cover both the strongest Chinese model family (Qwen3-ASR)
and the most widely used one worldwide (Whisper).

## Maintenance and feedback

This is a personal project, and it will be maintained: upstream models and dependencies will be tracked,
bugs fixed, and every issue read. The model ecosystem moves fast, so engine support will follow it — but
there is no promised roadmap or 24-hour response time. What you can expect is: “reported, read, fixed when
possible.”

Chinese users can open issues in Chinese directly — no need to translate first. Documentation and UI are
bilingual. This is a project led by a Chinese developer, and Chinese feedback is welcome, not a tolerated
exception.

## How it works

```
audio/video in
   │
   ▼
┌────────────────────────────────────────────────────────────┐
│ Pipeline (model-agnostic, each stage replaceable)          │
│ decode 16 kHz mono → VAD chunk → ASR → align → clean/write │
└───────┬──────────────────┬───────────────────┬─────────────┘
        │                  │                   │
   engine API          role API             outputs/history
   capabilities()      Aligner              txt / srt
   transcribe()        Diarizer (reserved)  JSON snapshot
        │                  │
  Qwen3 family        Qwen3-ForcedAligner
  Whisper family      future: diarization, punctuation
```

- `engines/qwen3.py` covers the whole Qwen3-ASR family (0.6B/1.7B/future checkpoints are config strings);
  `engines/faster_whisper.py` covers turbo/large-v3.
- The aligner is registered under the `aligner` role: audio + arbitrary text in, timeline out. It is not
  coupled to any specific ASR engine.
- Each engine declares its dependencies as extras (`[qwen]`, `[whisper]`); the GUI detects missing packages
  and offers a one-click install.

Deep dive: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (Chinese).

## Outputs, history, configuration

- Output: `txt` always, `srt` optional, named after the input file, written to the configured folder
  (default `%USERPROFILE%\Documents\ASR 转录结果`).
- History: `%APPDATA%\asr-transcriber\history.json` with paths, timestamps, engine, language, full text and
  SRT snapshot.
- Config: `%APPDATA%\asr-transcriber\config.json`; logs: `%APPDATA%\asr-transcriber\logs\` (viewable in-app).
- Every path can be overridden with `ASR_TRANSCRIBER_HOME`, `ASR_TRANSCRIBER_MODEL_DIR` and
  `ASR_TRANSCRIBER_OUTPUT_DIR`.

## Developers

```powershell
# Environment (uv restores 320 pinned packages)
uv sync --extra qwen --extra whisper --extra vad --extra dev
uv run python -m asr_transcriber --self-check --deep

# CLI entry point (GUI alternative)
uv run python -m asr_transcriber "path\to\meeting.mp4" --engine qwen3-asr-1.7b --lang auto --srt

# Tests
uv run pytest -m "not gpu and not slow and not gui"
uv run ruff check src tests scripts
```

Prepare the environment without launching the GUI:
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -NoLaunch`.

### Adding an engine

Zero code (same family): edit `%APPDATA%\asr-transcriber\engines.local.json`:

```json
{
  "engines": [
    {"engine_id": "qwen3-asr-0.6b", "adapter": "qwen3", "model_id": "Qwen/Qwen3-ASR-0.6B",
     "display_name": "Qwen3-ASR-0.6B (light)", "extra": "qwen"}
  ]
}
```

New family: implement `capabilities()` and `transcribe()` on an `AsrEngine` subclass and register an
`EngineSpec`. Pipeline, GUI, history and SRT pick it up automatically — see
`src/asr_transcriber/engines/faster_whisper.py` for a complete example.

## UI language

- **First launch**: a Simplified/Traditional Chinese Windows system gets the Chinese UI; everything else gets English. The choice is persisted and no longer follows later system changes.
- **Switch anytime**: the header button always shows the *target* language — `切换为中文` in the English UI and `Switch to English` in the Chinese UI. Switching rebuilds the widgets in place: no restart, and running/queued tasks are untouched.
- **One catalog**: English strings live in [`src/asr_transcriber/locales/en.json`](src/asr_transcriber/locales/en.json); Chinese originals are the keys. Missing entries fall back to Chinese with a warning instead of crashing or rendering blank.
- **Re-detect**: delete `%APPDATA%\asr-transcriber\config.json` (or use a new machine) and the next launch follows the system language again.

## Using models outside the list

The **Add model** button next to the engine dropdown accepts:

1. **A Hugging Face repo ID** such as `Qwen/Qwen3-ASR-0.6B` — downloaded through the configured `HF_ENDPOINT` (hf-mirror by default);
2. **A local model folder** containing `config.json` and weights — loaded directly, no download.

The model must belong to a supported adapter family (Qwen3-ASR or faster-whisper). The dialog validates the repo/folder structure; on success the model appears in the dropdown immediately (no restart) and is written to `%APPDATA%\asr-transcriber\engines.local.json`. Missing dependencies go through the existing extras prompt; a brand-new architecture is rejected with “needs a new adapter” instead of failing silently. Hand-edited broken entries stay visible in the dropdown as “invalid config: reason” (disabled) rather than disappearing.

## Quality

- Tests: **62 passed, 2 skipped** (`pytest -m "not gpu and not slow and not gui"`), covering pipeline,
  VAD chunk planning, cleanup, SRT, history, output renaming and engine-family extension; GUI smoke 2 passed.
- Real-model end-to-end (30 s chunks, RTX 5070 Ti Laptop): audio CER **1.58%**, key content 22/22, RTF 0.390;
  video CER 2.53%, 20/22, RTF 0.289; SRT 11 cues, monotonic and inside the media duration.
- Progress evidence on a 3:45 video: after ~35 s of decode/chunking/model load, progress advances every
  4–12 s until 90%, then align/write to 100%. Reports live in [docs/testing/](docs/testing/).
- Clean-machine bootstrap (no Python/uv/ffmpeg, minimal PATH): runtime ready in **362.2 s** (uv 16.3s,
  Python 105.4s, PyTorch 213.8s, other deps 8.6s, portable ffmpeg 4.6s, preflight 13.3s); see
  [docs/testing/bootstrap-bare.md](docs/testing/bootstrap-bare.md).

## Privacy

No uploads, accounts or telemetry. Model weights are fetched from hf-mirror on first use only, after which
everything is offline. Committed test reports have machine-specific paths and usernames removed; only
reproducible relative paths and metrics remain.

## Known limitations

1. No speaker diarization (the `diarizer` role is reserved but has no model yet).
2. Qwen3-ASR has no native timestamps; alignment depends on ForcedAligner and falls back to estimates when
   the aligner is missing or the audio is too long.
3. Long audio is chunked at 30 s; chunk boundaries can duplicate words or merge short sentences.
4. int8 CPU mode is much slower than GPU; use a GPU for long recordings.
5. Windows-first; Linux/macOS are not release-tested.
6. The first download is ~9 GB and depends on your network.
7. History snapshots consume disk space; capped at 500 entries by default.
8. Chinese punctuation is restored by post-processing; commas/question marks in English context stay ASCII.
9. No live microphone, streaming or subtitle burn-in.

## Roadmap

- [ ] Speaker diarization (pyannote / 3D-Speaker) as a `diarizer` role
- [ ] Punctuation and ITN as standalone model roles
- [ ] Streaming progress for very long files (resume per chunk)
- [ ] macOS / Linux packaging and CI artifacts
- [ ] More engine families: FunASR/Paraformer, Whisper.cpp

## Acknowledgements

Qwen3-ASR and Qwen3-ForcedAligner (Alibaba Qwen), faster-whisper (SYSTRAN), silero-vad, PySide6 and
qfluentwidgets, ffmpeg. This project would not exist without them.

## License

[MIT](LICENSE)
