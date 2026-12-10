# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""用 Impact Pack 的 FaceDetailer + YOLOv8 人脸检测修脸（走 ComfyUI API）。

比 SVFR 轻：只裁脸区、512×512、4 步 Lightning，逐帧重绘后再拼回视频。
依赖：
  - custom_nodes/ComfyUI-Impact-Subpack（提供 UltralyticsDetectorProvider）
  - models/ultralytics/bbox/face_yolov8m.pt
  - 2D checkpoint（config.models.checkpoint_2d，4 步 Lightning）

用法：
  python restore_faces_detailer.py --video "…\\shot_006.mp4"
  python restore_faces_detailer.py --video a.mp4 --frames 24 --out b.mp4   # 先试 1 秒
  python restore_faces_detailer.py --video a.mp4 --denoise 0.55 --steps 4

默认输出到原文件同目录，文件名加 "_facefix"。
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
                      json={"prompt": workflow, "client_id": "face-detailer"},
                      timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"提交失败：{r.status_code} {r.text[:600]}")
    return r.json()["prompt_id"]


def wait(prompt_id, timeout=3600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = api(f"/history/{prompt_id}")
        if prompt_id in h:
            return h[prompt_id]
        time.sleep(3)
    raise SystemExit("超时：FaceDetailer 任务没跑完")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--checkpoint", default=CFG["models"].get("checkpoint_2d", ""))
    ap.add_argument("--detector", default="bbox/face_yolov8m.pt")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--negative", default="")
    ap.add_argument("--steps", type=int, default=4)
    ap.add_argument("--cfg", type=float, default=1.0)
    ap.add_argument("--denoise", type=float, default=0.5)
    ap.add_argument("--guide-size", type=float, default=512)
    ap.add_argument("--max-size", type=float, default=1024)
    ap.add_argument("--crop-factor", type=float, default=3.0)
    ap.add_argument("--feather", type=int, default=5)
    ap.add_argument("--bbox-threshold", type=float, default=0.5)
    ap.add_argument("--bbox-dilation", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--frames", type=int, default=0, help="0=整段；先试 24 帧可快速验证")
    ap.add_argument("--fps", type=float, default=24)
    ap.add_argument("--timeout", type=int, default=3600)
    a = ap.parse_args()

    if not a.checkpoint:
        raise SystemExit("config.models.checkpoint_2d 为空，先补 2D checkpoint 名")
    src = Path(a.video).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到视频：{src}")
    try:
        api("/system_stats", timeout=5)
    except Exception:
        raise SystemExit("ComfyUI 没在运行，先启动它")

    face_prompt = a.prompt or (
        "close-up of a 36-year-old Chinese man's face, short black hair, "
        "light stubble, natural skin texture, detailed eyes, sharp focus, "
        "cinematic lighting")
    neg = a.negative or (
        "blurry, low quality, deformed face, distorted eyes, cartoon, "
        "painting, plastic skin, extra fingers")

    wf = {
        "1": {"class_type": "VHS_LoadVideoPath", "inputs": {
            "video": str(src).replace("\\", "/"),
            "force_rate": 0, "custom_width": 0, "custom_height": 0,
            "frame_load_cap": a.frames, "skip_first_frames": 0,
            "select_every_nth": 1, "format": "None",
        }},
        "2": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": a.checkpoint}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["2", 1], "text": face_prompt}},
        "4": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["2", 1], "text": neg}},
        "5": {"class_type": "UltralyticsDetectorProvider",
              "inputs": {"model_name": a.detector}},
        "6": {"class_type": "FaceDetailer", "inputs": {
            "image": ["1", 0],
            "model": ["2", 0],
            "clip": ["2", 1],
            "vae": ["2", 2],
            "guide_size": a.guide_size,
            "guide_size_for": True,
            "max_size": a.max_size,
            "seed": a.seed,
            "steps": a.steps,
            "cfg": a.cfg,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["3", 0],
            "negative": ["4", 0],
            "denoise": a.denoise,
            "feather": a.feather,
            "noise_mask": True,
            "force_inpaint": True,
            "bbox_threshold": a.bbox_threshold,
            "bbox_dilation": a.bbox_dilation,
            "bbox_crop_factor": a.crop_factor,
            "sam_detection_hint": "center-1",
            "sam_dilation": 0,
            "sam_threshold": 0.93,
            "sam_bbox_expansion": 0,
            "sam_mask_hint_threshold": 0.7,
            "sam_mask_hint_use_negative": "False",
            "drop_size": 10,
            "bbox_detector": ["5", 0],
            "wildcard": "",
            "cycle": 1,
        }},
        "7": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["6", 0],
            "frame_rate": a.fps,
            "loop_count": 0,
            "filename_prefix": f"facefix/{src.stem}",
            "format": "video/h264-mp4",
            "pingpong": False,
            "save_output": True,
            "audio": ["1", 2],
        }},
    }

    print(f"提交 FaceDetailer：{src.name}  steps={a.steps} cfg={a.cfg} denoise={a.denoise} "
          f"guide={a.guide_size:g} frames={a.frames or 'all'}")
    t0 = time.time()
    pid = submit(wf)
    hist = wait(pid, a.timeout)

    outdir = Path(CFG["comfy_root"]) / "output"
    found = None
    for node in hist.get("outputs", {}).values():
        for item in (node.get("gifs") or node.get("images") or node.get("videos") or []):
            name = item.get("filename", "")
            if name.endswith((".mp4", ".webm", ".mkv")):
                base = outdir / (item.get("subfolder") or "")
                cand = base / name
                if not cand.is_file():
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

    dst = Path(a.out) if a.out else src.with_name(src.stem + "_facefix" + src.suffix)
    if not dst.is_absolute():
        dst = Path.cwd() / dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    shutil.move(str(found), str(dst))
    print(f"写出：{dst}（{dst.stat().st_size / 1e6:.1f} MB，耗时 {time.time() - t0:.0f}s）")
    return 0


if __name__ == "__main__":
    sys.exit(main())