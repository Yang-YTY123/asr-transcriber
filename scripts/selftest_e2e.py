"""真实模型端到端自测：音频 + 视频 + SRT + 准确率评估。

用法（在项目 venv 内）：
    python scripts/selftest_e2e.py --engine qwen3-asr-1.7b
    python scripts/selftest_e2e.py --engine faster-whisper-large-v3-turbo

结果写入 ``docs/testing/``（JSON + Markdown，便于贴进 README）。
"""

from __future__ import annotations

import argparse
import itertools
import json
import statistics
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIXTURES = ROOT / "tests" / "fixtures" / "generated"
REPORT_DIR = ROOT / "docs" / "testing"

#: 关键内容覆盖：数字/日期、易错词、绕口令、英文术语
KEY_TOKENS = [
    "二零二六",
    "十二月",
    "两点十五",
    "四七二九",
    "五零三",
    "一百二十八万",
    "三十七点五",
    "饕餮",
    "魑魅魍魉",
    "囫囵吞枣",
    "四是四",
    "十是十",
    "四十",
    "黑化肥",
    "红鲤鱼",
    "meeting",
    "latency",
    "memory",
    "quarterly",
    "report",
    "Mark",
    "一三八",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="真实模型端到端自测")
    parser.add_argument("--engine", default="qwen3-asr-1.7b")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--model-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=REPORT_DIR)
    parser.add_argument("--skip-video", action="store_true")
    args = parser.parse_args()

    ensure_assets()
    reference = (FIXTURES / "reference_zh.txt").read_text(encoding="utf-8")
    reference_norm = normalize(reference)

    from asr_transcriber.core.config import AppConfig
    from asr_transcriber.core.env import configure_hf_environment
    from asr_transcriber.core.logging_setup import setup_logging
    from asr_transcriber.engines.manager import EngineManager
    from asr_transcriber.pipeline.runner import PipelineOptions, TranscriptionPipeline
    from asr_transcriber.roles.base import RoleContext
    from asr_transcriber.roles.registry import resolve_aligner

    config = AppConfig.load()
    model_dir = args.model_dir or config.resolved_model_dir()
    configure_hf_environment(model_dir=model_dir)
    setup_logging()
    out_dir = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    transcript_dir = out_dir / "transcripts"
    transcript_dir.mkdir(exist_ok=True)

    results: list[dict[str, object]] = []
    manager = EngineManager(model_dir=model_dir, device_preference=args.device)
    try:
        manager.refresh_device(args.device)
        caps = manager.capabilities(args.engine)
        print(f"引擎：{args.engine} | 设备：{manager.device.label} | 原生时间戳：{caps.native_timestamps}")
        engine = manager.get(args.engine, load_progress=_load_progress)
        print("加载模型中（首次会下载权重）…")
        engine.load()

        aligner = None
        if not caps.native_timestamps:
            aligner = resolve_aligner(
                config.aligner_id,
                RoleContext(device=manager.device, model_dir=model_dir),
            )
            print(f"对齐器：{getattr(aligner, 'capabilities', lambda: None)()!r}" if aligner else "对齐器：无")

        cases = [("audio", FIXTURES / "zh_test_1min.wav")]
        video = FIXTURES / "zh_test_1min.mp4"
        if not args.skip_video and video.exists():
            cases.append(("video", video))

        for kind, media in cases:
            print(f"\n=== 端到端：{kind} → {media.name} ===")
            events: list[float] = []
            # 每个用例单独一个输出目录，避免同名产物被加上 (1) 后缀
            case_dir = transcript_dir / kind
            case_dir.mkdir(parents=True, exist_ok=True)
            pipeline = TranscriptionPipeline(
                engine,
                aligner,
                PipelineOptions(
                    language_mode="auto",
                    want_srt=True,
                    output_dir=case_dir,
                ),
                on_progress=lambda event, bucket=events: bucket.append(event.fraction),
            )
            started = time.perf_counter()
            result = pipeline.run(media)
            elapsed = time.perf_counter() - started

            produced = result.text
            metrics = evaluate(reference_norm, produced)
            srt_report = inspect_srt(result.output_srt, result.duration)
            monotonic = all(b >= a for a, b in itertools.pairwise(events))
            record = {
                "case": kind,
                "media": media.name,
                "engine": args.engine,
                "device": manager.device.label,
                "elapsed_seconds": round(elapsed, 2),
                "audio_seconds": round(result.duration, 2),
                "rtf": round(elapsed / max(0.1, result.duration), 3),
                "language": result.language,
                "char_count": len(result.text),
                "has_srt": result.output_srt is not None,
                "aligner": result.aligner_id,
                "estimated_timestamps": result.estimated_timestamps,
                "progress_monotonic": monotonic,
                "text": produced,
                "metrics": metrics,
                "srt": srt_report,
                "notes": result.notes,
                "output_txt": str(result.output_txt),
                "output_srt": str(result.output_srt) if result.output_srt else None,
            }
            results.append(record)

            print(f"语言：{result.language}｜{len(result.text)} 字｜耗时 {elapsed:.1f}s（RTF {record['rtf']}）")
            print(f"CER：{metrics['cer']:.2%}｜关键内容命中：{metrics['key_hit']}/{metrics['key_total']}")
            print(f"SRT：{srt_report}")
            print(f"文本：{produced[:220]}…")

        summary = build_summary(results)
        (out_dir / f"selftest-{args.engine}.json").write_text(
            json.dumps({"results": results, "summary": summary}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        markdown = render_markdown(results, summary, args.engine)
        report_path = out_dir / "SELFTEST.md"
        report_path.write_text(markdown, encoding="utf-8")
        print(f"\n报告已写入：{report_path}")
        return 0 if summary["passed"] else 1
    finally:
        manager.shutdown()


def evaluate(reference: str, produced: str) -> dict[str, object]:
    produced_norm = normalize(produced)
    distance = levenshtein(reference, produced_norm)
    cer = distance / max(1, len(reference))

    hits = [token for token in KEY_TOKENS if normalize(token) in produced_norm]
    missed = [token for token in KEY_TOKENS if token not in hits]
    digits = digit_sequence(produced_norm) == digit_sequence(reference)
    return {
        "cer": round(cer, 4),
        "distance": distance,
        "reference_chars": len(reference),
        "produced_chars": len(produced_norm),
        "key_hit": len(hits),
        "key_total": len(KEY_TOKENS),
        "key_missed": missed,
        "digit_sequence_match": digits,
    }


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def digit_sequence(text: str) -> str:
    mapping = str.maketrans("零一二三四五六七八九", "0123456789")
    return "".join(ch for ch in text.translate(mapping) if ch.isdigit())


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            change = previous[j - 1] + (ca != cb)
            current.append(min(insert, delete, change))
        previous = current
    return previous[-1]


def inspect_srt(path: Path | None, audio_duration: float) -> dict[str, object]:
    if path is None or not path.exists():
        return {"exists": False}
    text = path.read_text(encoding="utf-8")
    blocks = [block for block in text.split("\n\n") if block.strip()]
    times: list[tuple[float, float]] = []
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        start, end = [part.strip() for part in lines[1].split("-->")]
        times.append((parse_ts(start), parse_ts(end)))
    monotonic = all(second[0] >= first[0] for first, second in itertools.pairwise(times))
    durations = [end - start for start, end in times]
    return {
        "exists": True,
        "cues": len(times),
        "monotonic": monotonic,
        "max_cue_duration": round(max(durations), 2) if durations else 0,
        "last_end": round(times[-1][1], 2) if times else 0,
        "within_duration": bool(times) and times[-1][1] <= audio_duration + 1.5,
        "preview": text.split("\n\n")[0] if text.strip() else "",
    }


def parse_ts(value: str) -> float:
    hours, minutes, rest = value.split(":")
    seconds, millis = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def build_summary(results: list[dict[str, object]]) -> dict[str, object]:
    if not results:
        return {"passed": False}
    cers = [float(record["metrics"]["cer"]) for record in results]  # type: ignore[index]
    hits = sum(int(record["metrics"]["key_hit"]) for record in results)  # type: ignore[index]
    total = sum(int(record["metrics"]["key_total"]) for record in results)  # type: ignore[index]
    srt_ok = all(bool(record["srt"]["exists"]) for record in results)  # type: ignore[index]
    progress_ok = all(bool(record["progress_monotonic"]) for record in results)
    passed = (
        statistics.mean(cers) <= 0.25
        and hits / max(1, total) >= 0.6
        and srt_ok
        and progress_ok
    )
    return {
        "passed": passed,
        "mean_cer": round(statistics.mean(cers), 4),
        "key_hit": hits,
        "key_total": total,
        "srt_ok": srt_ok,
        "progress_ok": progress_ok,
    }


def render_markdown(results: list[dict[str, object]], summary: dict[str, object], engine: str) -> str:
    device = str(results[0]["device"]) if results else "-"
    aligner = str(results[0].get("aligner") or "无") if results else "无"
    estimated = all(bool(record.get("estimated_timestamps")) for record in results) if results else False
    lines = [
        f"# 端到端自测报告 · {engine}",
        "",
        f"- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 设备：{device}",
        f"- 时间轴：{aligner}（{'估算' if estimated else '强制对齐'}）",
        f"- 平均 CER：{summary['mean_cer']:.2%}",
        f"- 关键内容命中：{summary['key_hit']}/{summary['key_total']}",
        "- 通过阈值：平均 CER ≤ 25%、关键内容命中 ≥ 60%、SRT 与进度检查通过",
        f"- 结论：{'通过' if summary['passed'] else '未通过'}",
        "",
        "| 用例 | 媒体 | 设备 | 音频 | 耗时 | RTF | 语言 | 字数 | CER | 关键命中 | SRT | 字幕数 |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: |",
    ]
    for record in results:
        metrics = record["metrics"]  # type: ignore[index]
        srt = record["srt"]  # type: ignore[index]
        lines.append(
            "| {case} | {media} | {device} | {audio:.1f}s | {elapsed:.1f}s | {rtf} | {language} | "
            "{chars} | {cer:.2%} | {hit}/{total} | {srt_ok} | {cues} |".format(
                case=record["case"],
                media=record["media"],
                device=str(record["device"]).replace("|", "/"),
                audio=float(record["audio_seconds"]),
                elapsed=float(record["elapsed_seconds"]),
                rtf=record["rtf"],
                language=record["language"],
                chars=record["char_count"],
                cer=float(metrics["cer"]),
                hit=metrics["key_hit"],
                total=metrics["key_total"],
                srt_ok="✓" if srt.get("exists") else "✗",
                cues=srt.get("cues", 0),
            )
        )
    lines += ["", "## 转录文本", ""]
    for record in results:
        lines += [f"### {record['case']} · {record['media']}", "", "```text", str(record["text"]), "```", ""]
    lines += ["## 缺失的关键内容", ""]
    for record in results:
        missed = record["metrics"]["key_missed"]  # type: ignore[index]
        lines.append(f"- {record['case']}：{('、'.join(missed)) if missed else '无'}")
    return "\n".join(lines) + "\n"


def ensure_assets() -> None:
    audio = FIXTURES / "zh_test_1min.wav"
    video = FIXTURES / "zh_test_1min.mp4"
    if audio.exists() and video.exists():
        return
    print("测试素材不存在，正在生成…")
    script = ROOT / "scripts" / "make_test_assets.py"
    subprocess.run([sys.executable, str(script)], check=True)


def _load_progress(fraction: float, message: str) -> None:
    sys.stdout.write(f"\r[模型] {fraction * 100:5.1f}% {message[:60]:<60}")
    sys.stdout.flush()
    if fraction >= 1.0:
        sys.stdout.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
