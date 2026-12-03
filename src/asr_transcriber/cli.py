"""开发者命令行入口：``python -m asr_transcriber <文件...>``。"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from pathlib import Path

from asr_transcriber import __version__
from asr_transcriber.core import paths
from asr_transcriber.core.config import AppConfig
from asr_transcriber.core.env import configure_hf_environment
from asr_transcriber.core.logging_setup import setup_logging
from asr_transcriber.core.models import LANGUAGE_NAMES
from asr_transcriber.engines import manager as engine_manager
from asr_transcriber.engines import registry
from asr_transcriber.pipeline.events import ProgressEvent
from asr_transcriber.pipeline.runner import PipelineOptions, TranscriptionPipeline
from asr_transcriber.roles.base import RoleContext
from asr_transcriber.roles.registry import resolve_aligner

log = logging.getLogger("asr_transcriber.cli")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="asr-transcriber",
        description="把音频/视频文件转录成文本（Qwen3-ASR / faster-whisper 双引擎）",
    )
    parser.add_argument("files", nargs="*", type=Path, help="一个或多个音视频文件")
    parser.add_argument("--engine", default=None, help="引擎 id，见 --list-engines")
    parser.add_argument(
        "--lang",
        default=None,
        choices=["auto", "zh", "en", "ja"],
        help="语言模式：auto / zh / en / ja",
    )
    parser.add_argument("--out", type=Path, default=None, help="输出目录")
    parser.add_argument("--srt", dest="srt", action="store_true", default=None, help="导出 SRT")
    parser.add_argument("--no-srt", dest="srt", action="store_false", help="不导出 SRT")
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default=None, help="推理设备")
    parser.add_argument("--model-dir", type=Path, default=None, help="模型缓存目录")
    parser.add_argument("--list-engines", action="store_true", help="列出可用引擎")
    parser.add_argument("--self-check", action="store_true", help="运行环境自检")
    parser.add_argument("--deep", action="store_true", help="自检时对模型做 sha256 深度校验")
    parser.add_argument("--strict", action="store_true", help="自检失败时返回非 0 退出码")
    parser.add_argument("--quiet", action="store_true", help="不输出进度")
    parser.add_argument("--print-text", action="store_true", help="把转录全文打印到 stdout")
    parser.add_argument("--version", action="version", version=f"asr-transcriber {__version__}")
    return parser


def _configure_console() -> None:
    """在 Windows 上把控制台与 stdio 切到 UTF-8。

    中文表格/转录文本在 GBK 代码页的旧控制台里会显示为乱码，这里主动切到 65001；
    输出被重定向到文件时也统一写 UTF-8，方便脚本消费。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.SetConsoleOutputCP(65001)
        kernel32.SetConsoleCP(65001)
    except Exception:  # pragma: no cover - 非交互环境没有控制台
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if (stream.encoding or "").lower().replace("-", "") not in ("utf8",):
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:  # pragma: no cover
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    args = build_parser().parse_args(argv)
    setup_logging()
    config = AppConfig.load()
    configure_hf_environment(model_dir=args.model_dir or config.resolved_model_dir())

    if args.list_engines:
        for spec in registry.list_specs():
            ready = "依赖就绪" if registry.engine_available(spec.engine_id) else "缺依赖"
            print(f"{spec.engine_id:38s} {spec.localized_name:34s} [{ready}] {spec.model_id}")
        return 0

    if args.self_check:
        return _run_self_check(config, deep=args.deep, strict=args.strict)

    if not args.files:
        build_parser().print_help()
        return 2

    failures = 0
    for source in args.files:
        if not source.is_file():
            print(f"跳过（文件不存在）：{source}", file=sys.stderr)
            failures += 1
            continue
        try:
            _transcribe_one(source, args, config)
        except KeyboardInterrupt:
            print("\n已中断", file=sys.stderr)
            return 130
        except Exception as exc:
            failures += 1
            print(f"失败：{source.name}：{exc}", file=sys.stderr)
            detail = getattr(exc, "detail", None)
            if detail:
                print(f"  详情：{detail}", file=sys.stderr)
            log.exception("命令行转录失败")
    return 0 if failures == 0 else 1


def _transcribe_one(source: Path, args: argparse.Namespace, config: AppConfig) -> None:
    engine_id = args.engine or config.engine_id
    language_mode = args.lang or config.language_mode
    want_srt = config.srt_enabled if args.srt is None else args.srt
    output_dir = args.out or config.resolved_output_dir()
    model_dir = args.model_dir or config.resolved_model_dir()
    device_pref = args.device or config.device

    manager = engine_manager.EngineManager(
        model_dir=model_dir,
        device=None,
        hf_endpoint=config.hf_endpoint,
    )
    try:
        manager.refresh_device(device_pref)

        caps = manager.capabilities(engine_id)
        engine = manager.get(engine_id, load_progress=_print_load_progress)
        aligner = None
        if want_srt and not caps.native_timestamps:
            aligner = resolve_aligner(
                config.aligner_id,
                RoleContext(device=manager.device, model_dir=model_dir),
            )

        options = PipelineOptions(
            language_mode=language_mode,  # type: ignore[arg-type]
            want_srt=want_srt,
            max_cue_chars=config.max_segment_chars,
            output_dir=output_dir,
        )
        start = time.perf_counter()
        pipeline = TranscriptionPipeline(
            engine,
            aligner,  # type: ignore[arg-type]
            options,
            on_progress=None if args.quiet else _progress_printer(),
            cancel_event=threading.Event(),
        )
        result = pipeline.run(source)
        elapsed = time.perf_counter() - start

        print(f"完成：{source.name}")
        print(f"  引擎：{registry.get_spec(engine_id).localized_name} · 设备：{manager.device.label}")
        print(
            f"  语言：{LANGUAGE_NAMES.get(result.language or '', result.language or '未知')}"
            f" · {len(result.text)} 字"
        )
        print(f"  耗时：{elapsed:.1f}s（音频 {paths.human_duration(result.duration)}）")
        print(f"  TXT：{result.output_txt}")
        if result.output_srt:
            print(f"  SRT：{result.output_srt}（{len(result.cues)} 条字幕）")
        for note in result.notes:
            print(f"  提示：{note}")
        if args.print_text:
            print("\n" + result.text)
    finally:
        manager.shutdown()


def _print_load_progress(fraction: float, message: str) -> None:
    sys.stderr.write(f"\r[模型] {fraction * 100:5.1f}% {message[:60]:<60}")
    sys.stderr.flush()
    if fraction >= 1.0:
        sys.stderr.write("\n")


def _progress_printer():  # type: ignore[no-untyped-def]
    state = {"last": -1.0, "stage": ""}

    def callback(event: ProgressEvent) -> None:
        percent = int(event.fraction * 100)
        if event.stage != state["stage"] or percent >= state["last"] + 5 or event.fraction >= 1.0:
            state["stage"] = event.stage
            state["last"] = percent
            processed = paths.human_duration(event.processed_seconds)
            total = paths.human_duration(event.total_seconds)
            sys.stderr.write(
                f"\r[{event.stage_label}] {percent:3d}%  {processed}/{total}  {event.message[:40]:<40}"
            )
            sys.stderr.flush()
        if event.fraction >= 1.0:
            sys.stderr.write("\n")

    return callback


def _run_self_check(config: AppConfig, *, deep: bool, strict: bool) -> int:
    from asr_transcriber.services import selfcheck

    print(f"自检：deep={deep}\n")
    results = selfcheck.run_checks(config, deep_models=deep)
    failed = 0
    for result in results:
        mark = {"ok": "OK", "warn": "!!", "fail": "XX"}.get(result.status, "??")
        print(f"[{mark}] {result.title}")
        for line in result.detail.splitlines():
            print(f"      {line}")
        if result.repair_action:
            print(f"      修复：{result.repair_label}（{result.repair_action}）")
        if result.status == "fail":
            failed += 1
    print(f"\n{selfcheck.summary(results)}")
    if strict and failed:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
