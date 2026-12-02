"""预下载模型权重（可在 GUI 之外提前准备，支持断点续传与 sha256 校验）。

用法：
    python scripts/download_models.py --engine qwen3-asr-1.7b --aligner
    python scripts/download_models.py --engine faster-whisper-large-v3-turbo
    python scripts/download_models.py --all
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")


def main() -> int:
    parser = argparse.ArgumentParser(description="预下载 ASR / 对齐模型")
    parser.add_argument("--engine", action="append", default=[], help="引擎 id（可多次指定）")
    parser.add_argument("--aligner", action="store_true", help="同时下载 Qwen3-ForcedAligner")
    parser.add_argument("--all", action="store_true", help="下载所有内置引擎 + 对齐器")
    parser.add_argument("--model-dir", type=Path, default=None)
    args = parser.parse_args()

    from asr_transcriber.core import paths
    from asr_transcriber.core.env import configure_hf_environment
    from asr_transcriber.engines import registry
    from asr_transcriber.roles.registry import ALIGNER
    from asr_transcriber.roles.registry import get_spec as get_role_spec
    from asr_transcriber.services import model_store

    configure_hf_environment(model_dir=args.model_dir or paths.default_model_dir())
    model_dir = args.model_dir or paths.default_model_dir()
    print(f"模型目录：{model_dir}\n镜像：{os.environ.get('HF_ENDPOINT')}")

    repos: list[str] = []
    if args.all:
        repos = [spec.model_id for spec in registry.list_specs()]
        repos.append(get_role_spec(ALIGNER, "qwen3-forced-aligner").model_id)
    else:
        for engine_id in args.engine:
            repos.append(registry.get_spec(engine_id).model_id)
        if args.aligner:
            repos.append(get_role_spec(ALIGNER, "qwen3-forced-aligner").model_id)

    if not repos:
        parser.print_help()
        return 2

    failed = 0
    for repo in dict.fromkeys(repos):
        print(f"\n=== {repo} ===")
        try:
            def progress(fraction: float, message: str) -> None:
                sys.stdout.write(f"\r{fraction * 100:5.1f}%  {message[:70]:<70}")
                sys.stdout.flush()

            path = model_store.ensure_model(repo, model_dir, progress=progress)
            print(f"\n完成：{path}")
        except Exception as exc:
            failed += 1
            print(f"\n失败：{exc}")
            detail = getattr(exc, "detail", None)
            if detail:
                print(detail)
    print("\n全部就绪" if not failed else f"\n{failed} 个模型失败")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
