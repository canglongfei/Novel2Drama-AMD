# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""用 Real-ESRGAN 等超分模型把成片/单镜放大 2 倍（走 ComfyUI API）。

为什么用它：H3 原生只到 768p，直接投屏观感发虚；超分是“精美感”最直接的一步。
本地模型放在 ComfyUI/models/upscale_models（已下好 RealESRGAN_x2plus / 4x-UltraSharp）。

用法：
  python upscale_video.py --video "…\\shot_002.mp4"
  python upscale_video.py --video a.mp4 --model 4x-UltraSharp.pth --out b.mp4
  python upscale_video.py --video a.mp4 --no-audio

默认输出到原文件同目录，文件名加 "_x2"。
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "config.json", encoding="utf-8-sig"))
COMFY = CFG.get("comfy_url", "http://127.0.0.1:8188").rstrip("/")


def api(path, **kw):
    r = requests.get(COMFY + path, timeout=kw.pop("timeout", 20), **kw)
    r.raise_for_status()
    return r.json()


def submit(workflow):
    r = requests.post(COMFY + "/prompt",
                      json={"prompt": workflow, "client_id": "upscaler"},
                      timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"提交失败：{r.status_code} {r.text[:400]}")
    return r.json()["prompt_id"]


def wait(prompt_id, timeout=7200):
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = api(f"/history/{prompt_id}")
        if prompt_id in h:
            return h[prompt_id]
        time.sleep(3)
    raise SystemExit("超时：超分任务没跑完")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--model", default="RealESRGAN_x2plus.pth")
    ap.add_argument("--out", default="")
    ap.add_argument("--fps", type=float, default=0, help="0=沿用原视频")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--no-sharpen", action="store_true", help="只超分，不做锐化")
    ap.add_argument("--unsharp", default="5:5:1.0:5:5:0.0")
    ap.add_argument("--crf", type=int, default=16)
    a = ap.parse_args()

    src = Path(a.video).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到视频：{src}")
    try:
        api("/system_stats", timeout=5)
    except Exception:
        raise SystemExit("ComfyUI 没在运行，先启动它")

    # 取原视频帧率
    fps = a.fps
    if not fps:
        try:
            info = api(f"/object_info/VHS_LoadVideoPath")   # 只为确认节点存在
            fps = 24.0
        except Exception:
            fps = 24.0

    wf = {
        "1": {"class_type": "VHS_LoadVideoPath", "inputs": {
            "video": str(src).replace("\\", "/"),
            "force_rate": 0, "custom_width": 0, "custom_height": 0,
            "frame_load_cap": 0, "skip_first_frames": 0, "select_every_nth": 1,
            "format": "None",
        }},
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": a.model}},
        "3": {"class_type": "ImageUpscaleWithModel",
              "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
        "4": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["3", 0],
            "frame_rate": fps,
            "loop_count": 0,
            "filename_prefix": f"upscaled/{src.stem}",
            "format": "video/h264-mp4",
            "pingpong": False,
            "save_output": True,
        }},
    }
    if not a.no_audio:
        wf["4"]["inputs"]["audio"] = ["1", 2]

    print(f"提交超分：{src.name} × {a.model}")
    pid = submit(wf)
    hist = wait(pid)

    outdir = Path(CFG["comfy_root"]) / "output"
    found = None
    for node in hist.get("outputs", {}).values():
        for item in (node.get("gifs") or node.get("images") or node.get("videos") or []):
            name = item.get("filename", "")
            if name.endswith((".mp4", ".webm", ".mkv")):
                base = outdir / (item.get("subfolder") or "")
                cand = base / name
                if not cand.is_file():                      # VHS 会把 -audio 去掉重命名
                    cand = base / name.replace("-audio", "")
                if not cand.is_file():
                    hits = sorted(base.glob(f"{src.stem}*.mp4"),
                                  key=lambda p: p.stat().st_mtime, reverse=True)
                    cand = hits[0] if hits else None
                if cand and cand.is_file():
                    found = cand
                    break
        if found:
            break
    if not found or not found.is_file():
        raise SystemExit("任务完成但没找到输出文件")

    dst = Path(a.out) if a.out else src.with_name(src.stem + "_x2" + src.suffix)
    if not dst.is_absolute():
        dst = Path.cwd() / dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(found), str(dst))
    print(f"超分写出：{dst}（{dst.stat().st_size / 1e6:.1f} MB）")

    if not a.no_sharpen:
        import subprocess
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff = "ffmpeg"
        tmp = dst.with_name(dst.stem + "_sharp" + dst.suffix)
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(dst),
               "-vf", f"unsharp={a.unsharp}",
               "-c:v", "libx264", "-crf", str(a.crf), "-preset", "medium",
               "-c:a", "copy", str(tmp)]
        r = subprocess.run(cmd)
        if r.returncode == 0 and tmp.is_file():
            tmp.replace(dst)
            print(f"已锐化：unsharp={a.unsharp} crf={a.crf}")
        else:
            print("锐化失败（超分结果保留）")
    return 0


if __name__ == "__main__":
    sys.exit(main())