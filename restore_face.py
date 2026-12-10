# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""用 SVFR（SVD 扩散修复）修视频里崩掉的人脸。

前提：models/SVFR 下四个权重 + models/checkpoints/svd_xt.safetensors +
      models/vae/svd.vae.fp16.safetensors 都已就位。

用法：
  python restore_face.py --video "…\\shot_006.mp4" --out "…\\shot_006_fixed.mp4" --steps 25
  python restore_face.py --video a.mp4 --mode bfr_color --crop-face

显存：SVD fp16 ~9.5G + SVFR unet ~3G，20G 卡能跑但别同时开别的。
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
MODEL_ROOT = Path(CFG["comfy_root"]) / "models"


def api(path, timeout=20):
    r = requests.get(COMFY + path, timeout=timeout)
    r.raise_for_status()
    return r.json()


def submit(wf):
    r = requests.post(COMFY + "/prompt",
                      json={"prompt": wf, "client_id": "svfr"}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"提交失败：{r.status_code} {r.text[:500]}")
    return r.json()["prompt_id"]


def wait(pid, timeout=7200):
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = api(f"/history/{pid}")
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                raise SystemExit("SVFR 失败：" + json.dumps(st, ensure_ascii=False)[:1200])
            return h[pid]
        time.sleep(3)
    raise SystemExit("超时")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=25)
    ap.add_argument("--seed", type=int, default=77)
    ap.add_argument("--mode", default="bfr")
    ap.add_argument("--frames", type=int, default=16, help="每次采样帧数")
    ap.add_argument("--chunk", type=int, default=16, help="decode_chunk_size")
    ap.add_argument("--overlap", type=int, default=3)
    ap.add_argument("--crop-face", action="store_true", default=True)
    ap.add_argument("--no-crop-face", dest="crop_face", action="store_false")
    ap.add_argument("--fps", type=float, default=24.0)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=512)
    a = ap.parse_args()

    src = Path(a.video).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到视频：{src}")
    try:
        api("/system_stats", timeout=5)
    except Exception:
        raise SystemExit("ComfyUI 没在运行")

    wf = {
        "1": {"class_type": "VHS_LoadVideoPath", "inputs": {
            "video": str(src).replace("\\", "/"),
            "force_rate": 0, "custom_width": 0, "custom_height": 0,
            "frame_load_cap": 0, "skip_first_frames": 0,
            "select_every_nth": 1, "format": "None"}},
        "2": {"class_type": "SVFR_LoadModel", "inputs": {
            "checkpoints": "svd_xt.safetensors",
            "vae": "svd.vae.fp16.safetensors",
            "unet": "face_restoration\\unet.pth",
            "yolo_ckpt": "face_align\\yoloface_v5m.pt",
            "id_ckpt": "face_restoration\\id_linear.pth",
            "insightface": "face_restoration\\insightface_glint360k.pth",
            "dtype": "fp16"}},
        "3": {"class_type": "SVFR_Sampler", "inputs": {
            "image": ["1", 0],
            "model": ["2", 0],
            "seed": a.seed,
            "width": a.width, "height": a.height,
            "decode_chunk_size": a.chunk,
            "n_sample_frames": a.frames,
            "steps": a.steps,
            "noise_aug_strength": 0.0,
            "overlap": a.overlap,
            "min_appearance_guidance_scale": 2.0,
            "max_appearance_guidance_scale": 2.0,
            "i2i_noise_strength": 1.0,
            "infer_mode": a.mode,
            "save_video": False,
            "crop_face_region": a.crop_face}},
        "4": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["3", 0],
            "audio": ["1", 2],
            "frame_rate": a.fps,
            "loop_count": 0,
            "filename_prefix": f"svfr/{src.stem}",
            "format": "video/h264-mp4",
            "pingpong": False,
            "save_output": True}},
    }

    print(f"提交 SVFR：{src.name} mode={a.mode} steps={a.steps}")
    t0 = time.time()
    pid = submit(wf)
    wait(pid)
    print(f"完成，用时 {time.time()-t0:.0f}s")

    outdir = Path(CFG["comfy_root"]) / "output" / "svfr"
    hits = sorted(outdir.glob(f"{src.stem}*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not hits:
        raise SystemExit(f"没找到输出：{outdir}")
    dst = Path(a.out)
    if not dst.is_absolute():
        dst = Path.cwd() / dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(hits[0]), str(dst))
    print(f"写出：{dst}（{dst.stat().st_size / 1e6:.1f} MB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())