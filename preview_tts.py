# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""音色试听：用指定引擎/音色合成一句样例，供 GUI 的【试听】按钮调用。

  python preview_tts.py --engine xfyun --voice aisjiuxu --out "%TEMP%\\p.mp3"
  python preview_tts.py --engine edge  --voice zh-CN-XiaoxiaoNeural --out p.mp3
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = ("二〇三五年，六月十一日，凌晨两点十七分。"
          "这封信……是谁送来的？")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="xfyun", choices=["xfyun", "edge"])
    ap.add_argument("--voice", required=True)
    ap.add_argument("--text", default=SAMPLE)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8-sig"))
    tts = cfg.get("tts", {})
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    try:
        if a.engine == "xfyun":
            sys.path.insert(0, str(HERE))
            from tts_xfyun import synth_to_file, XfyunError
            x = tts.get("xfyun", {})
            synth_to_file(a.text, a.voice, out,
                          api=x.get("api", "v2"),
                          speed=int(x.get("speed", 50)),
                          volume=int(x.get("volume", 52)),
                          pitch=int(x.get("pitch", 50)))
        else:
            import asyncio
            import edge_tts

            async def go():
                await edge_tts.Communicate(a.text, a.voice).save(str(out))

            asyncio.run(go())
    except Exception as e:                      # noqa: BLE001
        msg = str(e)
        print(f"试听合成失败：{msg}", file=sys.stderr)
        return 2

    if not out.is_file() or out.stat().st_size == 0:
        print("试听合成失败：输出文件为空", file=sys.stderr)
        return 2
    print("ok", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())