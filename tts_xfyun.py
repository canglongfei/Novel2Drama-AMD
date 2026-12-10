# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""
讯飞（iFlytek）语音合成 WebSocket 客户端 —— 给 pipeline 用的配音引擎。

支持两套接口（同一套 APPID / APIKey / APISecret，签名方式相同）：

  v2    在线语音合成（流式版）
        wss://tts-api.xfyun.cn/v2/tts
        发音人：xiaoyan / aisjiuxu / aisxping / aisjinger / aisbabyxu / xiaofeng
        音频：16kHz mono mp3，首包即出音，速度快

  super 超拟人 / 语音合成大模型（x4_* / x5_* / x6_* / x7_*）
        wss://cbm01.cn-huabei-1.xf-yun.com/v1/private/mcd9m97e6
        发音人：x4_lingxiaoxuan_oral（聆小璇）等，24kHz，情绪和呼吸感接近真人
        —— 需要在讯飞控制台开通“超拟人语音合成”，否则返回 11200 licc limit

凭据读取顺序：函数参数 > 环境变量（XFYUN_APP_ID / XFYUN_API_KEY / XFYUN_API_SECRET）
> config.json 的 tts.xfyun 段。

命令行：
  python tts_xfyun.py --list                     # 列出内置发音人
  python tts_xfyun.py --probe                    # 实测本账号能用的发音人
  python tts_xfyun.py --text "你好" --voice xiaoyan --out a.mp3
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import time
from email.utils import formatdate
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- 发音人目录
# v2 = 流式版；super = 超拟人/大模型。desc 给 GUI 显示，gender 用于自动分配角色。
VOICES: dict[str, list[dict]] = {
    "v2": [
        {"id": "xiaoyan", "name": "小燕", "desc": "女·通用", "gender": "F"},
        {"id": "aisjiuxu", "name": "小旭", "desc": "男·沉稳", "gender": "M"},
        {"id": "aisxping", "name": "小萍", "desc": "女·成熟", "gender": "F"},
        {"id": "aisjinger", "name": "小婧", "desc": "女·年轻", "gender": "F"},
        {"id": "xiaofeng", "name": "小峰", "desc": "男·青年", "gender": "M"},
        {"id": "aisbabyxu", "name": "许小宝", "desc": "童声", "gender": "C"},
    ],
    "super": [
        {"id": "x4_lingxiaoxuan_oral", "name": "聆小璇", "desc": "女·超拟人", "gender": "F"},
        {"id": "x4_lingxiaoyue_oral", "name": "聆小玥", "desc": "女·超拟人", "gender": "F"},
        {"id": "x4_lingyuzhao_oral", "name": "聆玉昭", "desc": "女·古风", "gender": "F"},
        {"id": "x4_lingfeizhe_oral", "name": "聆飞哲", "desc": "男·超拟人", "gender": "M"},
        {"id": "x4_lingxiaoli_oral", "name": "聆小莉", "desc": "女·甜", "gender": "F"},
        {"id": "x4_zijin_oral", "name": "紫金", "desc": "男·浑厚", "gender": "M"},
        {"id": "x4_lingxiaoyue_oral_emo", "name": "聆小玥·情感", "desc": "女·带情绪", "gender": "F"},
        {"id": "x4_lingfeiyi_oral_emo", "name": "聆飞逸·情感", "desc": "男·带情绪", "gender": "M"},
        {"id": "x5_lingxiaoxuan_flow", "name": "聆小璇·流式", "desc": "女·大模型", "gender": "F"},
        {"id": "x5_lingfeizhe_flow", "name": "聆飞哲·流式", "desc": "男·大模型", "gender": "M"},
        {"id": "x6_lingxiaoxuan_pro", "name": "聆小璇·专业", "desc": "女·大模型", "gender": "F"},
        {"id": "x6_lingfeihong_pro", "name": "聆飞鸿·专业", "desc": "男·大模型", "gender": "M"},
    ],
}

API_HOSTS = {
    "v2": ("tts-api.xfyun.cn", "/v2/tts"),
    "super": ("cbm01.cn-huabei-1.xf-yun.com", "/v1/private/mcd9m97e6"),
}

# 错误码 -> 中文解释（省得每次去翻文档）
ERROR_HINTS = {
    11200: "授权校验失败：该发音人没开通，或免费试用额度已用完（licc limit）。"
           "去讯飞控制台开通对应服务，或改用 --api v2 的发音人。",
    10105: "没有权限使用该接口（服务未开通）。",
    10106: "参数不合法。",
    10160: "请求数据格式非法。",
    10161: "签名校验失败：本机时间偏差过大，校准系统时间后重试。",
    10163: "发音人参数非法：这个 vcn 不在该接口支持的列表里。",
    10165: "APPID 无效或不存在。",
    10313: "服务端超时，可稍后重试。",
    10700: "服务内部错误，可稍后重试。",
}

# 这些错误重试没意义（授权/参数问题）
NO_RETRY = {10105, 10106, 10160, 10163, 10165, 11200}


class XfyunError(RuntimeError):
    def __init__(self, code: int, message: str, voice: str = ""):
        hint = ERROR_HINTS.get(code, "")
        self.code = code
        self.voice = voice
        self.raw = message
        text = f"讯飞 TTS 失败 code={code} {message}".strip()
        if voice:
            text += f"（发音人 {voice}）"
        if hint:
            text += f"\n  → {hint}"
        super().__init__(text)
        self.retryable = code not in NO_RETRY


# ---------------------------------------------------------------- 凭据
def load_credentials(cfg: dict | None = None) -> dict:
    """按 env > config.json 的顺序取凭据。"""
    if cfg is None:
        try:
            cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8-sig"))
        except Exception:
            cfg = {}
    x = (cfg.get("tts") or {}).get("xfyun") or {}
    return {
        "app_id": os.environ.get("XFYUN_APP_ID") or x.get("app_id", ""),
        "api_key": os.environ.get("XFYUN_API_KEY") or x.get("api_key", ""),
        "api_secret": os.environ.get("XFYUN_API_SECRET") or x.get("api_secret", ""),
    }


def _auth_url(host: str, path: str, api_key: str, api_secret: str) -> str:
    date = formatdate(timeval=None, localtime=False, usegmt=True)
    origin = f"host: {host}\ndate: {date}\nGET {path} HTTP/1.1"
    sig = base64.b64encode(
        hmac.new(api_secret.encode(), origin.encode(), hashlib.sha256).digest()
    ).decode()
    auth_origin = (
        f'api_key="{api_key}", algorithm="hmac-sha256", '
        f'headers="host date request-line", signature="{sig}"'
    )
    authorization = base64.b64encode(auth_origin.encode()).decode()
    return (
        f"wss://{host}{path}?authorization={quote(authorization, safe='')}"
        f"&date={quote(date, safe='')}&host={quote(host, safe='')}"
    )


# ---------------------------------------------------------------- 请求体
def _frame_v2(app_id: str, text: str, voice: str, speed: int, volume: int, pitch: int) -> dict:
    return {
        "common": {"app_id": app_id},
        "business": {
            "aue": "lame",                   # mp3
            "auf": "audio/L16;rate=16000",   # 输入文本编码无关，输出 16k
            "vcn": voice,
            "speed": speed,
            "volume": volume,
            "pitch": pitch,
            "tte": "UTF8",
        },
        "data": {"status": 2, "text": base64.b64encode(text.encode("utf-8")).decode()},
    }


def _frame_super(app_id: str, text: str, voice: str, speed: int, volume: int, pitch: int) -> dict:
    return {
        "header": {"app_id": app_id, "status": 2},
        "parameter": {
            "tts": {
                "vcn": voice,
                "speed": speed,
                "volume": volume,
                "pitch": pitch,
                "bgs": 0,
                "reg": 0,
                "rdn": 0,
                "rhy": 0,
                "audio": {"encoding": "lame", "sample_rate": 24000,
                          "channels": 1, "bit_depth": 16},
            }
        },
        "payload": {
            "text": {"encoding": "utf8", "compress": "raw", "format": "plain",
                     "status": 2, "seq": 0,
                     "text": base64.b64encode(text.encode("utf-8")).decode()}
        },
    }


# ---------------------------------------------------------------- 合成
def synth_bytes(text: str, voice: str, *, api: str = "v2", speed: int = 50,
                volume: int = 50, pitch: int = 50, timeout: float = 30,
                retries: int = 2, creds: dict | None = None) -> tuple[bytes, str]:
    """合成一段文本，返回 (mp3 字节, 实际使用的 api)。失败抛 XfyunError。"""
    if api not in API_HOSTS:
        raise ValueError(f"未知接口 {api}，只支持 {list(API_HOSTS)}")
    creds = creds or load_credentials()
    for k in ("app_id", "api_key", "api_secret"):
        if not creds.get(k):
            raise XfyunError(-1, f"缺少凭据 {k}：请填 config.json 的 tts.xfyun")
    try:
        import websocket  # websocket-client
    except ImportError:
        raise XfyunError(-1, "缺少 websocket-client：pip install websocket-client")

    host, path = API_HOSTS[api]
    url = _auth_url(host, path, creds["api_key"], creds["api_secret"])
    frame = (_frame_v2 if api == "v2" else _frame_super)(
        creds["app_id"], text, voice, speed, volume, pitch)

    last = None
    for attempt in range(retries + 1):
        audio = bytearray()
        try:
            ws = websocket.create_connection(
                url, timeout=timeout, sslopt={"cert_reqs": ssl.CERT_NONE})
            try:
                ws.send(json.dumps(frame, ensure_ascii=False))
                while True:
                    raw = ws.recv()
                    if not raw:
                        break
                    j = json.loads(raw)
                    if api == "v2":
                        code = j.get("code", 0)
                        if code:
                            raise XfyunError(code, j.get("message", ""), voice)
                        d = j.get("data", {})
                        if d.get("audio"):
                            audio += base64.b64decode(d["audio"])
                        if d.get("status") == 2:
                            break
                    else:
                        h = j.get("header", {})
                        code = h.get("code", 0)
                        if code:
                            raise XfyunError(code, h.get("message", ""), voice)
                        a = j.get("payload", {}).get("audio", {})
                        if a.get("audio"):
                            audio += base64.b64decode(a["audio"])
                        if a.get("status") == 2 or h.get("status") == 2:
                            break
            finally:
                try:
                    ws.close()
                except Exception:
                    pass
        except XfyunError as e:
            last = e
            if not e.retryable or attempt >= retries:
                raise
        except Exception as e:                       # 网络/超时
            last = XfyunError(-1, f"{type(e).__name__}: {e}", voice)
            if attempt >= retries:
                raise last
        else:
            if not audio:
                raise XfyunError(-1, "服务返回空音频", voice)
            return bytes(audio), api
        time.sleep(0.8 * (attempt + 1))
    raise last or XfyunError(-1, "未知错误", voice)


# ---------------------------------------------------------------- 文本切分
_SENT_SPLIT = re.compile(r"(?<=[。！？!?；;…])|(?<=\.)\s+")


def split_text(text: str, limit_bytes: int = 6000) -> list[str]:
    """按句切成多段，每段不超过 limit_bytes（讯飞单次上限 8000 字节，留余量）。"""
    text = (text or "").strip()
    if not text:
        return []
    pieces = [p.strip() for p in _SENT_SPLIT.split(text) if p and p.strip()]
    if not pieces:
        pieces = [text]
    out, buf = [], ""
    for p in pieces:
        cand = buf + p
        if len(cand.encode("utf-8")) > limit_bytes and buf:
            out.append(buf)
            buf = p
        else:
            buf = cand
    if buf:
        out.append(buf)
    return out


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def synth_to_file(text: str, voice: str, out_path, **kw) -> str:
    """合成到文件；长文本自动分段后拼接（mp3 帧拼接，解码器可正常播）。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    parts = split_text(text)
    if not parts:
        raise ValueError("文本为空")
    if len(parts) == 1:
        data, _ = synth_bytes(parts[0], voice, **kw)
        out_path.write_bytes(data)
        return str(out_path)

    tmpdir = Path(tempfile.mkdtemp(prefix="xfyun_"))
    files = []
    for i, part in enumerate(parts):
        data, _ = synth_bytes(part, voice, **kw)
        f = tmpdir / f"{i:03d}.mp3"
        f.write_bytes(data)
        files.append(f)

    lst = tmpdir / "list.txt"
    lst.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", str(out_path)])
    if r.returncode != 0 or not out_path.is_file():
        raise XfyunError(-1, "分段音频拼接失败")
    return str(out_path)


# ---------------------------------------------------------------- 探测
PROBE_TEXT = "这是讯飞语音合成的一次试听，用来判断这个声音像不像真人。"


def probe(api: str = "v2", voices: list[str] | None = None, outdir=None) -> dict:
    """实测本账号可用的发音人，返回 {voice: (ok, info)}。"""
    voices = voices or [v["id"] for v in VOICES.get(api, [])]
    outdir = Path(outdir or (HERE / "_probe_audio" / api))
    outdir.mkdir(parents=True, exist_ok=True)
    res = {}
    for v in voices:
        t0 = time.time()
        try:
            data, _ = synth_bytes(PROBE_TEXT, v, api=api, retries=0)
            f = outdir / f"{v}.mp3"
            f.write_bytes(data)
            res[v] = (True, f"{len(data)}B {time.time() - t0:.1f}s")
        except XfyunError as e:
            res[v] = (False, f"code={e.code} {e.raw[:60]}")
        except Exception as e:
            res[v] = (False, f"{type(e).__name__}: {e}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="讯飞 TTS 客户端")
    ap.add_argument("--text", default="")
    ap.add_argument("--file", default="", help="从文本文件读入")
    ap.add_argument("--voice", default="xiaoyan")
    ap.add_argument("--api", default="v2", choices=list(API_HOSTS))
    ap.add_argument("--out", default="out.mp3")
    ap.add_argument("--speed", type=int, default=50)
    ap.add_argument("--volume", type=int, default=50)
    ap.add_argument("--pitch", type=int, default=50)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--probe", action="store_true")
    a = ap.parse_args(argv)

    if a.list:
        for api, items in VOICES.items():
            print(f"[{api}]")
            for v in items:
                print(f"  {v['id']:26s} {v['name']:10s} {v['desc']}")
        return 0

    if a.probe:
        for api in ("v2", "super"):
            print(f"=== {api} ===")
            for v, (ok, info) in probe(api).items():
                print(f"  {'OK  ' if ok else 'FAIL'} {v:26s} {info}")
        return 0

    text = a.text
    if a.file:
        text = Path(a.file).read_text(encoding="utf-8-sig")
    if not text:
        print("没有文本。用 --text 或 --file。")
        return 2
    path = synth_to_file(text, a.voice, a.out, api=a.api,
                         speed=a.speed, volume=a.volume, pitch=a.pitch)
    print("写出:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())