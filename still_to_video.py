# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""静帧 → 视频：给星空、星图、示意图、道具特写这类“视频模型拍不细”的镜头用。

流程：SDXL 出高分辨率静帧（1024 级）→ ffmpeg zoompan 做缓推/缓拉 → 带静音轨的 mp4。
比让 H3 直接生成星点锐得多，而且快。

用法：
  python still_to_video.py --prompt "wide night sky over a Chinese city, Scorpius ..." ^
      --out "…\\shot_star.mp4" --duration 5
  python still_to_video.py --prompt "…" --zoom out --out a.mp4

注意：prompt 里不要写 text / label / diagram 文字，静帧上出现文字洗不掉。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "config.json", encoding="utf-8-sig"))
URL = CFG["comfy_url"].rstrip("/")


def http_json(path, body=None, timeout=30):
    url = URL + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def gen_still(prompt, negative, w, h, steps, cfg, seed, tag):
    ckpt = CFG["models"]["checkpoint_2d"]
    wf = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": w, "height": h, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "seed": seed, "steps": steps, "cfg": cfg,
            "sampler_name": "dpmpp_2m", "scheduler": "karras",
            "positive": ["2", 0], "negative": ["3", 0],
            "latent_image": ["4", 0], "denoise": 1.0}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage",
              "inputs": {"images": ["6", 0], "filename_prefix": f"stills/{tag}"}},
    }
    pid = http_json("/prompt", {"prompt": wf, "client_id": "still2video"})["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < 600:
        time.sleep(2)
        hist = http_json(f"/history/{pid}")
        if pid in hist:
            st = hist[pid].get("status", {})
            if st.get("status_str") == "error":
                raise SystemExit("静帧生成失败：" + json.dumps(st, ensure_ascii=False)[:800])
            break
    else:
        raise SystemExit("静帧生成超时")

    outdir = Path(CFG["comfy_root"]) / "output" / "stills"
    files = sorted(outdir.glob(f"{tag}*.png"), key=os.path.getmtime)
    if not files:
        raise SystemExit(f"没找到静帧输出：{outdir}")
    return files[-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--negative", default="text, letters, captions, watermark, blurry, low quality, noise")
    ap.add_argument("--still-width", type=int, default=1152)
    ap.add_argument("--still-height", type=int, default=768)
    ap.add_argument("--width", type=int, default=768, help="成片宽")
    ap.add_argument("--height", type=int, default=512, help="成片高")
    ap.add_argument("--duration", type=float, default=5.0)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--zoom", choices=["in", "out", "none"], default="in")
    ap.add_argument("--zoom-amount", type=float, default=0.12)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--steps", type=int, default=12)
    ap.add_argument("--cfg", type=float, default=4.0)
    ap.add_argument("--keep-still", action="store_true")
    a = ap.parse_args()

    tag = Path(a.out).stem
    still = gen_still(a.prompt, a.negative, a.still_width, a.still_height,
                      a.steps, a.cfg, a.seed, tag)
    print(f"静帧：{still}")

    frames = max(1, int(round(a.duration * a.fps)))
    W, H = a.width, a.height
    big = f"{int(W * 1.25)}:-2"          # 先放大再 zoompan，减少抖动
    if a.zoom == "none":
        zp = f"zoompan=z=1.0:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={a.fps}"
    elif a.zoom == "in":
        zp = (f"zoompan=z='min(1+{a.zoom_amount}*on/{frames},{1 + a.zoom_amount})'"
              f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={a.fps}")
    else:
        zp = (f"zoompan=z='max({1 + a.zoom_amount}-{a.zoom_amount}*on/{frames},1)'"
              f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={a.fps}")

    vf = (f"scale={big},{zp},"
          f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0, a.duration - 0.35):.2f}:d=0.35,"
          f"format=yuv420p")
    out = Path(a.out)
    if not out.is_absolute():
        out = HERE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
           "-loop", "1", "-framerate", str(a.fps), "-t", f"{a.duration:.2f}", "-i", str(still),
           "-f", "lavfi", "-t", f"{a.duration:.2f}", "-i", "anullsrc=r=32000:cl=stereo",
           "-vf", vf, "-c:v", "libx264", "-crf", "16", "-preset", "medium",
           "-c:a", "aac", "-b:a", "96k", "-shortest", str(out)]
    r = subprocess.run(cmd)
    if r.returncode != 0 or not out.is_file():
        raise SystemExit("ffmpeg 合成失败")
    print(f"写出：{out}（{out.stat().st_size / 1e6:.1f} MB，{a.duration:.1f}s {W}x{H}）")

    if not a.keep_still:
        try:
            still.unlink()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())