"""``python -m asr_transcriber`` 入口。

- 带参数：走命令行转录（开发者/备用路径）
- 不带参数：启动 GUI
"""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from asr_transcriber.cli import main as cli_main

        return cli_main(sys.argv[1:])
    from asr_transcriber.app import main as gui_main

    return gui_main([])


if __name__ == "__main__":
    raise SystemExit(main())
