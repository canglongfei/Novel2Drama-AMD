# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""
Generate one character reference sheet with SDXL (RealVisXL Lightning),
save it to pipeline/refs/<name>.png and ComfyUI/input/novel_ref_<name>.png.

Usage:
  python make_character_ref.py --name hero --prompt "22-year-old Chinese woman, long black hair, pale blue silk hanfu with silver embroidery, ..."
"""
import argparse
import json
import os
import shutil
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "config.json", encoding="utf-8"))


def http_json(url, data=None, timeout=30):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="hero")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--negative", default="low quality, blurry, deformed face, extra limbs, text, watermark, multiple people")
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1024)
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--cfg", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=20260101)
    args = ap.parse_args()

    ckpt = CFG["models"]["checkpoint_2d"]
    url = CFG["comfy_url"].rstrip("/")
    prompt = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": args.prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": args.negative, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": args.width, "height": args.height, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "seed": args.seed, "steps": args.steps, "cfg": args.cfg,
            "sampler_name": "dpmpp_2m", "scheduler": "karras",
            "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "denoise": 1.0}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": f"novel_refs/{args.name}"}},
    }
    pid = http_json(url + "/prompt", {"prompt": prompt, "client_id": "ref-gen"})["prompt_id"]
    print("queued", pid, flush=True)
    t0 = time.time()
    while True:
        time.sleep(3)
        hist = http_json(f"{url}/history/{pid}")
        if pid not in hist:
            continue
        st = hist[pid]["status"]
        if st.get("status_str") == "error":
            raise SystemExit("generation failed: " + json.dumps(st, ensure_ascii=False)[:2000])
        if st.get("completed") or st.get("status_str") == "success":
            break
        if time.time() - t0 > 600:
            raise SystemExit("timeout")

    outdir = Path(CFG["comfy_root"]) / "output" / "novel_refs"
    files = sorted(outdir.glob(f"{args.name}_*.png"), key=os.path.getmtime)
    if not files:
        raise SystemExit(f"no output in {outdir}")
    dst = HERE / "refs" / f"{args.name}.png"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(files[-1], dst)
    inp = Path(CFG["comfy_root"]) / "input" / f"novel_ref_{args.name}.png"
    shutil.copy2(files[-1], inp)
    print("saved", dst)
    print("input name for LoadImage:", inp.name)


if __name__ == "__main__":
    main()
