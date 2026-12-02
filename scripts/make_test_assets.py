"""生成自测用的中文测试音频与视频（约 1 分钟）。

内容覆盖：数字、日期、易错词、绕口令、中英混说、电话号码。
优先用 edge-tts（音质好），不可用时回退 Windows SAPI（Huihui 中文语音）。
生成结果放到 ``tests/fixtures/generated/``（已在 .gitignore 中排除）。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "generated"

REFERENCE_TEXT = """现在是二零二六年十二月二日，星期三，下午两点十五分。
请在今天下午三点半，把编号为四七二九的文件送到五楼五零三房间。
这个项目的预算是一百二十八万元，比去年增长了百分之三十七点五。
请大家记住这些容易读错的词：熊、熊猫、饕餮、魑魅魍魉、龃龉、倥偬、囫囵吞枣、虚与委蛇。
下面是一段绕口令：四是四，十是十，十四是十四，四十是四十，谁能说准四十、十四、四十四，谁来试一试。
黑化肥发灰会挥发，灰化肥挥发会发黑。红鲤鱼与绿鲤鱼与驴。
中英文混合测试：我们下午两点开一个线上 meeting，讨论 API 的 latency 和 GPU 的 memory 使用情况。
请把这份 quarterly report 发给 Mark，deadline 是本周五下午五点。
最后再说一遍电话号码：一三八零零一三八零零零，分机号是六六八八。
测试到此结束，感谢大家的配合。
"""


def synthesize_with_edge_tts(text: str, out_wav: Path) -> bool:
    """edge-tts 需要联网访问微软语音服务。"""
    try:
        import asyncio

        import edge_tts

        mp3_path = out_wav.with_suffix(".mp3")

        async def run() -> None:
            communicate = edge_tts.Communicate(text, voice="zh-CN-XiaoxiaoNeural", rate="-5%")
            await communicate.save(str(mp3_path))

        asyncio.run(run())
        if not mp3_path.exists() or mp3_path.stat().st_size < 10_000:
            return False
        _ffmpeg_convert(mp3_path, out_wav)
        mp3_path.unlink(missing_ok=True)
        return out_wav.exists()
    except Exception as exc:  # pragma: no cover - 依赖网络
        print(f"[edge-tts] 不可用：{exc}", file=sys.stderr)
        return False


def synthesize_with_sapi(text: str, out_wav: Path) -> bool:
    """Windows 自带中文语音（Huihui）。"""
    script = f"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$zh = $synth.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -eq 'zh-CN' }} | Select-Object -First 1
if (-not $zh) {{ throw '没有可用的中文语音' }}
$synth.SelectVoice($zh.VoiceInfo.Name)
$synth.Rate = 0
$synth.SetOutputToWaveFile('{str(out_wav).replace("'", "''")}')
$synth.Speak([Console]::In.ReadToEnd())
$synth.Dispose()
"""
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
    except Exception as exc:  # pragma: no cover
        print(f"[SAPI] 调用失败：{exc}", file=sys.stderr)
        return False
    if completed.returncode != 0 or not out_wav.exists():
        print(f"[SAPI] 失败：{(completed.stderr or '')[:400]}", file=sys.stderr)
        return False
    return out_wav.stat().st_size > 10_000


def _ffmpeg_convert(source: Path, target: Path, *, sample_rate: int = 16000) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-c:a",
        "pcm_s16le",
        str(target),
    ]
    subprocess.run(command, check=True, capture_output=True)


def make_video(audio: Path, out_mp4: Path) -> None:
    """用纯色画面 + 音频合成 mp4，用于验证"视频先抽音轨"链路。"""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=0x1f2a44:s=1280x720:r=25",
        "-i",
        str(audio),
        "-shortest",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        str(out_mp4),
    ]
    subprocess.run(command, check=True, capture_output=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成中文测试音频/视频")
    parser.add_argument("--out", type=Path, default=FIXTURES)
    parser.add_argument("--engine", choices=["auto", "edge", "sapi"], default="auto")
    args = parser.parse_args()

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    reference = out_dir / "reference_zh.txt"
    reference.write_text(REFERENCE_TEXT, encoding="utf-8")

    wav_path = out_dir / "zh_test_1min.wav"
    ok = False
    if args.engine in ("auto", "edge"):
        ok = synthesize_with_edge_tts(REFERENCE_TEXT, wav_path)
        if ok:
            print(f"已用 edge-tts 生成：{wav_path}")
    if not ok and args.engine in ("auto", "sapi"):
        ok = synthesize_with_sapi(REFERENCE_TEXT, wav_path)
        if ok:
            print(f"已用 Windows SAPI 生成：{wav_path}")
    if not ok:
        print("生成失败：没有可用的 TTS。", file=sys.stderr)
        return 1

    mp3_path = out_dir / "zh_test_1min.mp3"
    subprocess.run(
        [shutil.which("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-i", str(wav_path),
         "-c:a", "libmp3lame", "-b:a", "128k", str(mp3_path)],
        check=True,
        capture_output=True,
    )
    mp4_path = out_dir / "zh_test_1min.mp4"
    make_video(wav_path, mp4_path)

    duration = _probe_duration(wav_path)
    print(f"音频：{wav_path}（{duration:.1f}s）")
    print(f"视频：{mp4_path}")
    print(f"参考文本：{reference}")
    return 0


def _probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0.0
    completed = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True,
        text=True,
    )
    try:
        return float(completed.stdout.strip())
    except ValueError:
        return 0.0


if __name__ == "__main__":
    raise SystemExit(main())
