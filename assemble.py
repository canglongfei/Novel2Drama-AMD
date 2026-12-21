# -*- coding: utf-8 -*-
# =============================================================================
# 小说转短剧流水线 · V2.0.0
# 作者：B站：弑神者十香  |  GitHub：canglongfei
# 版权：Copyright (c) 2026 弑神者十香（B站）/ canglongfei（GitHub）
# 许可：MIT（见 LICENSE）。请保留本品牌署名，勿去除品牌后转售。
# =============================================================================
"""
拼接镜头成片 + 字幕 + 自动配音混音（讯飞 / Edge-TTS 双引擎）。

用法：
  python assemble.py --shots shots.json [--burn] [--tts] [--tts-engine xfyun|edge|auto]

流程：
  1. ffmpeg concat 所有 shot_XXX.mp4 -> <project>_draft.mp4
  2. --tts 时：逐镜头把 narration / dialogue 按句合成，
     句间插入自然停顿，按镜头时长排布时间轴，
     原视频背景音压低（默认 30%）并在人声出现时自动闪避（ducking），
     最后输出带字幕的成片
  3. 由 dialogue 生成 SRT；--burn 烧字幕，否则封装 mov_text 软字幕

配音引擎（config.json -> tts.engine）：
  xfyun  讯飞语音合成（WebSocket，v2 流式版 / super 超拟人），需要联网
  edge   微软 Edge-TTS，免费、音色多，但情绪表达偏平
  auto   先用讯飞自检，失败自动退回 Edge
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots_io import ShotsFormatError, load_shots  # noqa: E402

# 配置惰性加载：import 时不再读 config.json；main() 里按 --config 读取。
CFG = {}
TTS = {}
EDGE_CFG = {}
XF_CFG = {}


def load_config(path=None):
    """读取配置并刷新全局 CFG/TTS/EDGE_CFG/XF_CFG；失败给中文提示。"""
    global CFG, TTS, EDGE_CFG, XF_CFG
    p = Path(path) if path else (HERE / "config.json")
    try:
        with open(p, encoding="utf-8-sig") as fh:
            CFG = json.load(fh)
    except FileNotFoundError:
        raise SystemExit(f"找不到配置文件：{p}，请检查路径或用 --config 指定")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"配置文件不是合法 JSON：{p}（{exc}）")
    TTS = CFG.get("tts", {}) or {}
    EDGE_CFG = TTS.get("edge", {}) or {}
    XF_CFG = TTS.get("xfyun", {}) or {}
    return CFG


def log(*a):
    print(*a, flush=True)


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        import shutil
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("找不到 ffmpeg：请安装 ffmpeg 并加入 PATH，或 pip install imageio-ffmpeg")
        return exe


def duration_of(path):
    import av
    with av.open(str(path)) as c:
        if c.duration:
            return float(c.duration) / 1000000.0
        # 优先音频流；静帧视频（still_to_video）没有音频，要退回视频流
        stream = c.streams.audio[0] if c.streams.audio else c.streams.video[0]
        return float(stream.duration * stream.time_base)


def srt_time(t):
    h = int(t // 3600); m = int((t % 3600) // 60); s = int(t % 60); ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------- 文本切句 ----------------
_SENT = re.compile(r"[^。！？!?；;…\n]+[。！？!?；;…]*")


def split_sentences(text):
    text = (text or "").strip()
    if not text:
        return []
    out = [m.group(0).strip() for m in _SENT.finditer(text)]
    return [p for p in out if p] or [text]


def ends_hard(s):
    return bool(s) and s[-1] in "。！？!?…；;"


# ---------------- 情绪 -> 参数 ----------------
# Edge-TTS：没有情感标签，只能用语速/音高近似
EDGE_EMO = {
    "_default": ("+10%", "+0Hz"),
    "平静": ("+0%", "+0Hz"),
    "温柔": ("-6%", "-3Hz"),
    "激动": ("+16%", "+7Hz"),
    "愤怒": ("+13%", "+9Hz"),
    "悲伤": ("-14%", "-5Hz"),
    "紧张": ("+11%", "+4Hz"),
    "恐惧": ("+13%", "+8Hz"),
    "惊讶": ("+9%", "+6Hz"),
    "欢快": ("+11%", "+6Hz"),
    "冷静": ("-2%", "-1Hz"),
    "calm": ("+0%", "+0Hz"),
    "tender": ("-6%", "-3Hz"),
    "excited": ("+16%", "+7Hz"),
    "angry": ("+13%", "+9Hz"),
    "sad": ("-14%", "-5Hz"),
    "tense": ("+11%", "+4Hz"),
    "afraid": ("+13%", "+8Hz"),
    "surprised": ("+9%", "+6Hz"),
    "happy": ("+11%", "+6Hz"),
}

# 讯飞：speed / volume / pitch 都是 0~100，50 = 标准
XF_EMO = {
    "_default": (50, 52, 50),
    "平静": (48, 50, 50),
    "温柔": (44, 47, 47),
    "激动": (58, 57, 56),
    "愤怒": (56, 58, 57),
    "悲伤": (42, 45, 46),
    "紧张": (55, 53, 54),
    "恐惧": (56, 54, 56),
    "惊讶": (54, 55, 55),
    "欢快": (57, 55, 55),
    "冷静": (46, 49, 49),
    "calm": (48, 50, 50),
    "tender": (44, 47, 47),
    "excited": (58, 57, 56),
    "angry": (56, 58, 57),
    "sad": (42, 45, 46),
    "tense": (55, 53, 54),
    "afraid": (56, 54, 56),
    "surprised": (54, 55, 55),
    "happy": (57, 55, 55),
}

# ---------------- 八维情绪向量 ----------------
# 喜 / 怒 / 哀 / 惧 / 厌恶 / 低落 / 惊喜 / 平静，每维 0~1。
# 每维对 (语速, 音量, 音高) 的偏移，单位是 0~100 的“点”，50 = 标准。
EMO_VEC_EFFECT = {
    "喜": (7, 4, 6),
    "怒": (5, 9, 3),
    "哀": (-8, -5, -5),
    "惧": (7, -3, 7),
    "厌恶": (-4, -2, -3),
    "低落": (-9, -6, -6),
    "惊喜": (6, 5, 9),
    "平静": (0, 0, 0),
}
EMO_KEY_ALIASES = {
    "happy": "喜", "joy": "喜", "喜": "喜",
    "anger": "怒", "angry": "怒", "怒": "怒",
    "sad": "哀", "sadness": "哀", "哀": "哀",
    "fear": "惧", "afraid": "惧", "惧": "惧",
    "disgust": "厌恶", "厌恶": "厌恶",
    "low": "低落", "down": "低落", "低落": "低落",
    "surprise": "惊喜", "surprised": "惊喜", "惊喜": "惊喜",
    "calm": "平静", "平静": "平静",
}


def emotion_to_params(emotion="", vec=None, strength=1.0, is_narr=False):
    """情绪 -> 讯飞用的 (speed, volume, pitch)，0~100。

    有八维向量时用向量加权；否则用离散标签表。strength 只缩放向量偏移，
    “平静”权重越高，情绪偏移越弱（平静本来就是锚点）。
    """
    if is_narr:
        speed = float(XF_CFG.get("narrator_speed", 46))
        vol = float(XF_CFG.get("volume", 52))
        pitch = 50.0
    elif isinstance(vec, dict) and vec:
        speed = vol = pitch = 50.0      # 有向量就以中性为基准，避免和标签重复叠加
    else:
        speed, vol, pitch = XF_EMO.get(emotion, XF_EMO["_default"])

    if isinstance(vec, dict) and vec:
        ds = dv = dp = 0.0
        for k, v in vec.items():
            key = EMO_KEY_ALIASES.get(str(k).strip().lower(), str(k).strip())
            eff = EMO_VEC_EFFECT.get(key)
            if not eff:
                continue
            try:
                w = max(0.0, min(1.0, float(v)))
            except (TypeError, ValueError):
                continue
            ds += eff[0] * w
            dv += eff[1] * w
            dp += eff[2] * w
        s = max(0.0, min(2.0, float(strength or 1.0)))
        try:
            calm = max(0.0, min(1.0, float(vec.get("平静", vec.get("calm", 0)) or 0)))
        except (TypeError, ValueError):
            calm = 0.0
        k = s * (1.0 - 0.5 * calm)
        speed += ds * k
        vol += dv * k
        pitch += dp * k

    def clamp(x):
        return round(max(0.0, min(100.0, x)))

    return clamp(speed), clamp(vol), clamp(pitch)


def params_to_edge(speed, vol, pitch):
    """把 0~100 的参数折成 Edge-TTS 的 rate / pitch 字符串。"""
    rate = int(round((speed - 50) * 0.9))
    pitch_hz = int(round((pitch - 50) * 0.7))
    return f"{rate:+d}%", f"{pitch_hz:+d}Hz"


# ---------------- Edge-TTS ----------------
def ensure_edge_tts() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        log("edge-tts 未安装：请先执行 pip install edge-tts（开源版不再自动联网安装）")
        return False


def edge_clip(text, voice, out_path, rate="+10%", pitch="+0Hz"):
    import asyncio
    import edge_tts

    async def _go():
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        await com.save(str(out_path))

    asyncio.run(_go())


# ---------------- 讯飞 ----------------
def xfyun_ready() -> bool:
    return bool(XF_CFG.get("app_id") and XF_CFG.get("api_key") and XF_CFG.get("api_secret"))


def xfyun_clip(text, voice, out_path, speed, volume, pitch, api):
    from tts_xfyun import synth_to_file
    synth_to_file(text, voice, out_path, api=api, speed=speed,
                  volume=volume, pitch=pitch)


# ---------------- 配音调度 ----------------
class Synth:
    """统一两种引擎的合成入口。"""

    def __init__(self, engine, args):
        self.engine = engine
        self.args = args
        self.api = args.xfyun_api or XF_CFG.get("api", "v2")
        self.jitter = float(XF_CFG.get("jitter", 0.3) or 0)
        self.fails = []

    def clip(self, text, voice, out_mp3, emotion="", is_narr=False, vec=None, strength=1.0):
        if self.engine == "xfyun":
            speed, vol, pitch = emotion_to_params(emotion, vec, strength, is_narr)
            speed, vol, pitch = self._jitter(text, speed, vol, pitch)
            xfyun_clip(text, voice, out_mp3, speed, vol, pitch, self.api)
        else:
            if isinstance(vec, dict) and vec:
                speed, vol, pitch = emotion_to_params(emotion, vec, strength, is_narr)
                rate, pit = params_to_edge(speed, vol, pitch)
            else:
                rate, pit = EDGE_EMO.get(emotion, EDGE_EMO["_default"])
                if is_narr:
                    rate = self.args.narrator_rate
            edge_clip(text, voice, out_mp3, rate, pit)

    def _jitter(self, text, speed, vol, pitch):
        """同一句话/相似句的韵律总是完全一致 -> 听感机械。用文本哈希做微小扰动。"""
        if self.jitter <= 0:
            return speed, vol, pitch
        h = int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16)
        amp_s = max(1, round(4 * self.jitter))
        amp_p = max(1, round(3 * self.jitter))
        amp_v = max(1, round(3 * self.jitter))
        speed += (h % (2 * amp_s + 1)) - amp_s
        pitch += ((h >> 8) % (2 * amp_p + 1)) - amp_p
        vol += ((h >> 16) % (2 * amp_v + 1)) - amp_v
        clamp = lambda x: max(0, min(100, x))
        return clamp(speed), clamp(vol), clamp(pitch)


def resolve_engine(want, args):
    if want in ("edge", "xfyun"):
        return want
    if not xfyun_ready():
        log("未配置讯飞凭据，使用 Edge-TTS")
        return "edge"
    try:
        from tts_xfyun import synth_bytes
        synth_bytes("试音", args.tts_voice, api=args.xfyun_api or XF_CFG.get("api", "v2"),
                    retries=0, timeout=15)
        log("讯飞接口自检通过")
        return "xfyun"
    except Exception as e:
        log(f"讯飞接口自检失败（{str(e).splitlines()[0]}），本次改用 Edge-TTS")
        return "edge"


# ---------------- 音频处理 ----------------
TRIM = ("silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB:detection=peak,"
        "areverse,"
        "silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB:detection=peak,"
        "areverse")


def normalize_clip(src, dst):
    """去掉首尾静音 + 头尾小淡入淡出 + 统一 48k 单声道 wav。"""
    af = (TRIM + ",afade=t=in:st=0:d=0.010,"
          "areverse,afade=t=in:st=0:d=0.015,areverse")
    r = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(src), "-af", af, "-ar", "48000", "-ac", "1",
                        "-c:a", "pcm_s16le", str(dst)])
    if r.returncode != 0 or not Path(dst).is_file():
        # 裁剪失败就退化成直接转码，不中断整条流水线
        subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(src), "-ar", "48000", "-ac", "1",
                        "-c:a", "pcm_s16le", str(dst)], check=True)
    return dst


def atempo_filter(factor: float) -> str:
    """ffmpeg atempo 单级只支持 0.5~2.0，超范围串多级。"""
    parts = []
    f = factor
    while f > 2.0:
        parts.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        parts.append("atempo=0.5")
        f *= 2.0
    parts.append(f"atempo={f:.4f}")
    return ",".join(parts)


def build_tts_track(clips, out_wav):
    """clips: [(start_sec, wav_path, fit_factor)] -> 整条配音轨。"""
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
    fc_parts, mix_labels = [], []
    for i, (start, path, factor) in enumerate(clips):
        cmd += ["-i", str(path)]
        delay_ms = max(0, int(round(start * 1000)))
        f = f"[{i}:a]"
        if abs(factor - 1.0) > 0.02:
            f += atempo_filter(factor) + ","
        f += f"adelay={delay_ms}|{delay_ms}[d{i}]"
        fc_parts.append(f)
        mix_labels.append(f"[d{i}]")
    fc_parts.append("".join(mix_labels) + f"amix=inputs={len(clips)}:duration=longest:normalize=0[out]")
    cmd += ["-filter_complex", ";".join(fc_parts), "-map", "[out]",
            "-c:a", "pcm_s16le", str(out_wav)]
    log("拼接 TTS 配音轨 ...")
    subprocess.run(cmd, check=True)


def mix_audio(draft, tts_wav, bg_volume, tts_volume, out_mp4, duck=True, loudnorm=-16):
    """背景音压低 + 人声出现时自动闪避（sidechaincompress），比死压 30% 自然。
    loudnorm：整条混音做一次响度归一（目标 LUFS，0/None 关闭）。"""
    norm = f",loudnorm=I={loudnorm}:TP=-1.5:LRA=11" if loudnorm else ""
    if duck:
        fc = (f"[0:a]volume={bg_volume},highpass=f=70[bg];"
              f"[1:a]volume={tts_volume},"
              f"acompressor=threshold=0.10:ratio=3:attack=12:release=180:makeup=1.8,"
              f"asplit=2[voice][key];"
              f"[bg][key]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=380:makeup=1.0[bgd];"
              f"[bgd][voice]amix=inputs=2:duration=first:normalize=0{norm}[aout]")
        cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
               "-i", str(draft), "-i", str(tts_wav),
               "-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out_mp4)]
        log(f"混音：背景 {int(bg_volume * 100)}%（人声处自动闪避）+ 配音 {int(tts_volume * 100)}% ...")
        r = subprocess.run(cmd)
        if r.returncode == 0:
            return
        log("闪避混音失败，退回固定音量混音")

    fc = (f"[0:a]volume={bg_volume}[bg];"
          f"[1:a]volume={tts_volume}[voice];"
          f"[bg][voice]amix=inputs=2:duration=first:normalize=0{norm}[aout]")
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(draft), "-i", str(tts_wav),
           "-filter_complex", fc,
           "-map", "0:v", "-map", "[aout]",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out_mp4)]
    log(f"混音：背景 {int(bg_volume * 100)}% + 配音 {int(tts_volume * 100)}% ...")
    subprocess.run(cmd, check=True)


def split_with_pauses(text, p_ellipsis=0.45, p_dash=0.35):
    """把 “……” / “——” 切开，返回 [(片段, 段后停顿秒 or None)]。

    TTS 按整句念会把省略号吞掉，停顿全丢；切开单独合成再插入静音，
    0.4~0.5 秒的精准留白对自然度的提升比换音色更明显。
    """
    segs, buf = [], ""
    for part in re.split(r"(……|——|…)", text or ""):
        if part in ("……", "——", "…"):
            piece = buf.strip()
            if piece:
                segs.append((piece, p_dash if part == "——" else p_ellipsis))
            buf = ""
        else:
            buf += part
    tail = buf.strip()
    if tail:
        segs.append((tail, None))
    return segs or [(text, None)]


def plan_shot(segs, dur, lead, max_atempo):
    """segs: [(wav, 段后停顿秒)] -> (factor, [(start_offset, wav, dur)], overflow)"""
    durs = [duration_of(w) for w, _ in segs]
    total = sum(durs) + sum(g for _, g in segs[:-1])
    window = max(1.0, dur - lead - 0.12)
    factor = 1.0
    if total > window:
        factor = min(total / window, max_atempo)
    overflow = max(0.0, total / factor - window)
    placed, cursor = [], lead
    for (wav, gap), d in zip(segs, durs):
        placed.append((cursor, wav, d))
        cursor += d / factor + gap
    return factor, placed, overflow


def main(argv=None):
    # 先解析 --config，再加载配置（参数默认值依赖 config.tts）
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=str(HERE / "config.json"))
    known, _ = pre.parse_known_args(argv)
    load_config(known.config)

    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.json"), help="配置文件路径")
    ap.add_argument("--shots", default="shots.example.json")
    ap.add_argument("--project", default="")
    ap.add_argument("--burn", action="store_true", help="burn subtitles into video (needs libass)")
    ap.add_argument("--tts", action="store_true", help="按 narration / dialogue 自动配音并与背景音混音")
    ap.add_argument("--tts-engine", default=TTS.get("engine", "auto"),
                    choices=["auto", "xfyun", "edge"], help="配音引擎")
    ap.add_argument("--tts-voice", default=None, help="台词音色（讯飞 vcn 或 edge voice id）")
    ap.add_argument("--narrator-voice", default=None, help="旁白音色")
    ap.add_argument("--female-voice", default=None, help="女主台词音色（双主时用）")
    ap.add_argument("--narrator-rate", default=EDGE_CFG.get("narrator_rate", "+0%"),
                    help="仅 Edge：旁白语速")
    ap.add_argument("--xfyun-api", default="", choices=["", "v2", "super"],
                    help="讯飞接口：v2 流式版 / super 超拟人（默认读 config）")
    ap.add_argument("--bg-volume", type=float, default=TTS.get("bg_volume", 0.3))
    ap.add_argument("--tts-volume", type=float, default=TTS.get("tts_volume", 1.0))
    ap.add_argument("--no-duck", action="store_true", help="关闭人声闪避，固定音量混音")
    ap.add_argument("--sharpen", dest="sharpen", action="store_true", default=None,
                    help="成片锐化（默认开，见 config.tts.unsharp）")
    ap.add_argument("--no-sharpen", dest="sharpen", action="store_false", help="关闭成片锐化")
    ap.add_argument("--loudnorm", type=float, default=TTS.get("loudnorm", -16),
                    help="整条混音响度归一（LUFS，0=关闭）")
    ap.add_argument("--crf", type=int, default=18)
    args = ap.parse_args()
    if args.sharpen is None:
        args.sharpen = bool(TTS.get("sharpen", True))

    shots_path = Path(args.shots)
    if not shots_path.is_absolute():
        shots_path = HERE / shots_path
    try:
        data = load_shots(shots_path)
    except ShotsFormatError as e:
        raise SystemExit(f"【shots.json 格式不对】{e}")
    project = args.project or data.get("project") or shots_path.stem
    outdir = Path(CFG["paths"]["output"]) / project
    if not outdir.is_dir():
        raise SystemExit(f"no output dir: {outdir}")

    shots = data.get("shots", [])
    existing = []
    for s in shots:
        p = outdir / f"shot_{s['id']}.mp4"
        if p.is_file():
            existing.append((s, p))
    if not existing:
        raise SystemExit("no shot_XXX.mp4 found")

    tmp = Path(tempfile.mkdtemp(prefix="draft_"))
    listfile = tmp / "concat.txt"
    with open(listfile, "w", encoding="utf-8") as f:
        for _, p in existing:
            f.write("file '" + str(p).replace("'", "'\\''") + "'\n")

    draft = outdir / f"{project}_draft.mp4"
    log(f"concatenating {len(existing)} shots ...")
    subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(listfile), "-c", "copy", str(draft)], check=True)

    # ---------------- 自动 TTS 配音 ----------------
    draft_for_sub = draft
    if args.tts:
        has_text = [(s, p) for s, p in existing
                    if (s.get("dialogue") or "").strip() or (s.get("narration") or "").strip()]
        engine = resolve_engine(args.tts_engine, args)
        if engine == "edge":
            default_voice = EDGE_CFG.get("voice", "zh-CN-XiaoxiaoNeural")
            default_narr = EDGE_CFG.get("narrator_voice", "zh-CN-YunjianNeural")
        else:
            default_voice = TTS.get("voice", "aisjinger")
            default_narr = TTS.get("narrator_voice", "aisjiuxu")
        args.tts_voice = args.tts_voice or default_voice
        args.narrator_voice = args.narrator_voice or default_narr
        default_female = (EDGE_CFG.get("female_voice", "zh-CN-XiaoxiaoNeural")
                          if engine == "edge" else XF_CFG.get("female_voice", "aisjinger"))
        args.female_voice = args.female_voice or default_female
        # 音色和引擎对不上时自动纠正（比如切了引擎但 shots.json 里还是旧音色）
        if engine == "xfyun":
            args.tts_voice = args.tts_voice if "Neural" not in args.tts_voice else default_voice
            args.narrator_voice = args.narrator_voice if "Neural" not in args.narrator_voice else default_narr
        else:
            args.tts_voice = args.tts_voice if "Neural" in args.tts_voice else default_voice
            args.narrator_voice = args.narrator_voice if "Neural" in args.narrator_voice else default_narr

        if not has_text:
            log("没有台词/旁白，跳过 TTS。")
        elif engine == "edge" and not ensure_edge_tts():
            log("edge-tts 安装失败，跳过配音（成片仍会带背景音和字幕）。")
        else:
            log(f"配音引擎：{engine.upper()}　台词={args.tts_voice} / 旁白={args.narrator_voice}"
                f"　共 {len(has_text)} 个有文本的镜头")
            synth = Synth(engine, args)
            ttsdir = outdir / "tts"
            ttsdir.mkdir(exist_ok=True)
            clips = []
            shot_start = 0.0
            prev_end = -1.0
            lead = float(TTS.get("gap_lead", 0.15))
            gap_s = float(TTS.get("gap_sentence", 0.18))
            gap_p = float(TTS.get("gap_period", 0.26))
            p_ell = float(TTS.get("pause_ellipsis", 0.45))   # “……”后的留白
            p_dash = float(TTS.get("pause_dash", 0.35))      # “——”后的留白
            max_atempo = float(TTS.get("max_atempo", 1.35))
            ok_shot = 0

            for s, p in existing:
                dur = duration_of(p)
                sid = s["id"]
                narr = (s.get("narration") or "").strip()
                dial = (s.get("dialogue") or "").strip()
                emo = (s.get("emotion") or "").strip()
                vec = s.get("emotion_vec")
                power = float(s.get("strength") or 1.0)

                segs = []      # [(wav, 段后停顿秒)]

                def add_text(text, voice, is_narr, tag):
                    """按 句号/省略号/破折号 切分，逐段合成并给出停顿。"""
                    idx = 0
                    for sent in split_sentences(text):
                        pieces = split_with_pauses(sent, p_ell, p_dash)
                        for j, (piece, pause) in enumerate(pieces):
                            mp3 = ttsdir / f"shot_{sid}_{tag}{idx}.mp3"
                            wav = ttsdir / f"shot_{sid}_{tag}{idx}.wav"
                            idx += 1
                            try:
                                synth.clip(piece, voice, mp3,
                                           "平静" if is_narr else emo,
                                           is_narr=is_narr, vec=vec, strength=power)
                                normalize_clip(mp3, wav)
                                # 段内（省略号/破折号）用显式停顿；句末用句读停顿
                                gap = pause if pause is not None else (
                                    gap_p if ends_hard(sent) else gap_s)
                                segs.append((wav, gap))
                            except Exception as e:
                                synth.fails.append(f"shot_{sid} {tag}{idx}：{e}")
                                log(f"  shot_{sid} {tag}{idx} 合成失败：{str(e).splitlines()[0]}")

                add_text(narr, args.narrator_voice, True, "narr")
                # 双主：按角色性别挑台词音色（男主 args.tts_voice，女主 female_voice）
                v = (s.get("voice") or "").strip()
                if v and ((engine == "xfyun" and "Neural" in v) or
                          (engine == "edge" and "Neural" not in v)):
                    v = ""                       # 音色和引擎不匹配，作废
                if not v:
                    gender = str(s.get("speaker_gender") or s.get("gender") or "").lower()
                    speaker = str(s.get("speaker") or "")
                    female_names = TTS.get("female_names") or []
                    is_female = (gender in ("female", "f", "女", "女主", "女性")
                                 or any(n and n in speaker for n in female_names))
                    v = (args.female_voice if is_female else args.tts_voice) or args.tts_voice
                    if dial:
                        log(f"  shot_{sid} 台词音色：{v}" + ("（女主）" if is_female else "（男主）"))
                add_text(dial, v, False, "dial")

                if segs:
                    # 上一镜头的配音若溢出，这里往后推，避免两个人同时说话
                    start_at = max(shot_start + lead, prev_end + 0.10)
                    factor, placed, overflow = plan_shot(
                        segs, dur, start_at - shot_start, max_atempo)
                    for off, wav, d in placed:
                        clips.append((shot_start + off, wav, factor))
                        prev_end = max(prev_end, shot_start + off + d / factor)
                    ok_shot += 1
                    note = "　[文本偏长，配音已顺延]" if overflow > 0.12 else ""
                    emo_tag = f" 情绪={emo}" if emo else ""
                    if vec:
                        top = sorted(vec.items(), key=lambda kv: -kv[1])[:2]
                        emo_tag = " 情绪=" + "/".join(f"{k}{v:.1f}" for k, v in top)
                    log(f"  shot_{sid} {len(segs)} 段 / {dur:.1f}s 窗口 / 语速系数 {factor:.2f}"
                        f"{emo_tag}{note}")
                shot_start += dur

            if synth.fails:
                log(f"有 {len(synth.fails)} 条配音失败（其余正常）：")
                for f in synth.fails[:5]:
                    log("   - " + f.splitlines()[0])
            if clips:
                tts_wav = ttsdir / "tts_full.wav"
                build_tts_track(clips, tts_wav)
                draft_tts = outdir / f"{project}_draft_tts.mp4"
                mix_audio(draft, tts_wav, args.bg_volume, args.tts_volume,
                          draft_tts, duck=not args.no_duck, loudnorm=args.loudnorm)
                draft_for_sub = draft_tts
                log(f"配音完成：{ok_shot} 个镜头 / {len(clips)} 句")
                log("带配音的成片草稿:", draft_tts)
            else:
                log("所有配音都失败，跳过混音。")

    # ---------------- SRT ----------------
    t = 0.0
    cues = []
    for idx, (s, p) in enumerate(existing, 1):
        dur = duration_of(p)
        text = ((s.get("dialogue") or "").strip() or (s.get("narration") or "").strip())
        if text:
            cues.append((t + 0.15, t + max(0.4, dur - 0.15), text))
        t += dur
    srt = outdir / f"{project}.srt"
    if cues:
        with open(srt, "w", encoding="utf-8") as f:
            for i, (a, b, text) in enumerate(cues, 1):
                f.write(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n")
        log(f"srt: {srt} cues: {len(cues)}")
    else:
        log("没有字幕文本（dialogue / narration 都为空），跳过字幕")

    # ---------------- 字幕 + 最终输出 ----------------
    final = outdir / f"{project}_final.mp4"
    if not cues:
        # 没有字幕就别硬塞：直接把带配音的草稿当成品，省得 ffmpeg 报 "Unable to open .srt"
        import shutil
        try:
            shutil.copy2(draft_for_sub, final)
        except Exception as e:
            log(f"复制成片失败：{e}")
            return 1
        log("done（无字幕）:", final)
        return 0
    if args.burn or args.sharpen:
        vf = []
        if args.burn:
            sub = str(srt).replace("\\", "/").replace(":", "\\:")
            vf.append(f"subtitles='{sub}':force_style='FontName=Microsoft YaHei,FontSize=20,Outline=1'")
        if args.sharpen:
            vf.append("unsharp=" + str(TTS.get("unsharp", "5:5:0.8:5:5:0.0")))
        cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(draft_for_sub)]
        if cues:
            cmd += ["-i", str(srt)]
        cmd += ["-vf", ",".join(vf), "-map", "0:v", "-map", "0:a?",
                "-c:v", "libx264", "-crf", str(args.crf), "-preset", "medium",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        if cues:
            cmd += ["-map", "1:s", "-c:s", "mov_text", "-metadata:s:s:0", "language=chi"]
        cmd += [str(final)]
        log("重编码：字幕/锐化 ..." if cues else "重编码：锐化 ...")
    else:
        cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(draft_for_sub), "-i", str(srt),
               "-c", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=chi", str(final)]
        log("muxing subtitles ...")
    r = subprocess.run(cmd)
    if r.returncode != 0:
        log("ffmpeg failed; draft is still available:", draft_for_sub)
        return 1
    log("done:", final)
    return 0


if __name__ == "__main__":
    sys.exit(main())
