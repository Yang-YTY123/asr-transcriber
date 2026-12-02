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

#: 约 4 分钟的长文本，用于验证"转录过程中进度持续前进"。
LONG_TEXT = """各位同事上午好，今天是二零二六年十二月三日，星期四，上午九点四十分。
我们现在召开第四季度的项目复盘会，会议室是三楼三零二，会议预计持续四十分钟。
先看一下整体数据：本季度一共交付了三十七个版本，累计处理音频一万两千八百小时。
客户满意度从百分之八十六点四提升到百分之九十二点七，投诉率下降到百分之零点八。
第二个议题是成本，服务器费用比上季度增加了百分之十八点六，主要来自推理集群的扩容。
我们计划在明年一月十五日之前，把 GPU 的利用率从百分之四十三提高到百分之六十五。
接下来请张经理介绍华东区的进展，重点谈一谈 API 的 latency 和数据库的 throughput。
张经理：华东区这个季度新增了十二家企业客户，续约率是百分之九十四，回款周期缩短了七天。
技术上我们做了一次大版本重构，把单体服务拆成了六个微服务，部署时间从四十分钟降到六分钟。
不过也遇到了一些问题，比如缓存击穿、消息堆积、还有一次因为配置写错导致的线上故障。
那次故障发生在十一月八日凌晨两点十七分，持续了二十三分钟，影响了一千四百多个请求。
事后我们补齐了监控告警，把关键指标的采集频率从一分钟一次调整为十秒一次。
第三部分是明年的规划，关键词是稳定、效率、还有全球化。
我们准备在新加坡和法兰克福各建一个可用区，把跨境访问的延迟控制在两百毫秒以内。
预算方面，明年研发投入预计是一千六百五十万元，比今年增长百分之二十二点三。
人员方面计划招聘十五名工程师，其中算法岗五名，后端岗六名，测试岗四名。
下面进入讨论环节，请大家注意几个容易读错的词：饕餮、魑魅魍魉、龃龉、倥偬、囫囵吞枣、虚与委蛇。
还有一段绕口令，大家一起练一练：四是四，十是十，十四是十四，四十是四十，谁能说准四十、十四、四十四，谁来试一试。
黑化肥发灰会挥发，灰化肥挥发会发黑。红鲤鱼与绿鲤鱼与驴，驴说红鲤鱼比绿鲤鱼更红。
中英文混说的场景也要覆盖：请在 Friday 之前把 design doc 更新到 Confluence，然后 ping 一下 Rachel 和 Kevin。
我们的 SLA 是 99.95%，P99 的 response time 要低于 300 毫秒，错误率不能超过万分之五。
最后确认几个数字：采购单号是八八四七二九，发票金额是二十四万六千八百元，税率是百分之十三。
物流单号是 SF 一三八零零一三八零零零，预计三天后到达，收货人是李明，电话是幺三八零零一三八零零零。
会议纪要稍后发到群里，请大家在明天中午十二点之前补充意见。
如果没有其他问题，今天的会议就到这里，谢谢大家，散会。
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
    parser.add_argument("--long", action="store_true", help="额外生成约 4 分钟的长视频（验证进度）")
    args = parser.parse_args()

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    sets = [("zh_test_1min", REFERENCE_TEXT)]
    if args.long:
        sets.append(("zh_test_3min", LONG_TEXT))

    for stem, text in sets:
        if not _generate_set(text, stem, out_dir, args.engine):
            return 1
    return 0


def _generate_set(text: str, stem: str, out_dir: Path, engine: str) -> bool:
    (out_dir / f"reference_{stem}.txt").write_text(text, encoding="utf-8")
    wav_path = out_dir / f"{stem}.wav"
    ok = False
    if engine in ("auto", "edge"):
        ok = synthesize_with_edge_tts(text, wav_path)
        if ok:
            print(f"已用 edge-tts 生成：{wav_path}")
    if not ok and engine in ("auto", "sapi"):
        ok = synthesize_with_sapi(text, wav_path)
        if ok:
            print(f"已用 Windows SAPI 生成：{wav_path}")
    if not ok:
        print("生成失败：没有可用的 TTS。", file=sys.stderr)
        return False

    mp3_path = out_dir / f"{stem}.mp3"
    subprocess.run(
        [shutil.which("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-i", str(wav_path),
         "-c:a", "libmp3lame", "-b:a", "128k", str(mp3_path)],
        check=True,
        capture_output=True,
    )
    mp4_path = out_dir / f"{stem}.mp4"
    make_video(wav_path, mp4_path)

    duration = _probe_duration(wav_path)
    print(f"音频：{wav_path}（{duration:.1f}s）")
    print(f"视频：{mp4_path}")
    return True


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
