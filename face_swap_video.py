# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""逐帧换脸：用固定参考脸替换视频里最大的一张脸（治“男主换脸”）。

思路：H3 Ref2VA 在 4~6 步下跨镜身份约束不够，prompt/seed/参考图都试过仍漂；
最直接可靠的是后处理换脸——每帧检测最大脸，用 inswapper_128 换成 guiyun 的脸。

模型（hf-mirror 下载，放 models/faceswap）：
  det_10g.onnx / w600k_r50.onnx / inswapper_128.onnx
用法：
  python face_swap_video.py --video shot_001.mp4 --source refs/guiyun_face.png
  python face_swap_video.py --video final.mp4 --source refs/guiyun_face.png --crf 16
  python face_swap_video.py --image frame.png --source refs/guiyun_face.png --out swapped.png

只换“最大的一张脸”（主角），不换背景人物；检测不到脸/侧脸就原样保留。
音频用 ffmpeg 从原视频 copy 回来。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / "models" / "faceswap"
BUFFALO_DIR = HERE / "models" / "buffalo_l"


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def load_app(det_size=640):
    from insightface.app import FaceAnalysis
    # FaceAnalysis 会去 <root>/models/buffalo_l 找 det_10g.onnx / w600k_r50.onnx
    root = str(HERE / "models")
    app = FaceAnalysis(name="buffalo_l", root=root,
                       allowed_modules=["detection", "recognition"],
                       providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(det_size, det_size))
    return app


def load_swapper():
    from insightface.model_zoo import get_model
    path = MODEL_DIR / "inswapper_128.onnx"
    if not path.is_file():
        raise SystemExit(f"缺模型：{path}")
    return get_model(str(path), providers=["CPUExecutionProvider"])


def biggest_face(app, img):
    faces = app.get(img)
    if not faces:
        return None
    return max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))


def source_face(app, path):
    img = cv2.imread(str(path))
    if img is None:
        raise SystemExit(f"读不到源图：{path}")
    face = biggest_face(app, img)
    if face is None:
        raise SystemExit(f"源图里检测不到脸：{path}")
    return face


def swap_image(app, swapper, src_face, img):
    face = biggest_face(app, img)
    if face is None or float(face.det_score) < 0.4:
        return img, False
    return swapper.get(img, face, src_face, paste_back=True), True


def cosine(a, b):
    a = np.asarray(a, dtype=np.float32).ravel()
    b = np.asarray(b, dtype=np.float32).ravel()
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def process_video(app, swapper, src_face, src_path, dst_path, crf=16, max_frames=0, log_every=50):
    cap = cv2.VideoCapture(str(src_path))
    if not cap.isOpened():
        raise SystemExit(f"打不开视频：{src_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    if max_frames:
        total = min(total, max_frames) if total else max_frames

    tmp = dst_path.with_name(dst_path.stem + "_nosound.mp4")
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(tmp), fourcc, fps, (w, h))
    if not writer.isOpened():
        raise SystemExit(f"写不了临时视频：{tmp}")

    t0 = time.time()
    n = 0
    swapped = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        n += 1
        if max_frames and n > max_frames:
            break
        out, did = swap_image(app, swapper, src_face, frame)
        if did:
            swapped += 1
        writer.write(out)
        if n % log_every == 0:
            dt = time.time() - t0
            print(f"  {n}/{total or '?'} 帧，已换 {swapped}，{n/dt:.2f} fps", flush=True)
    cap.release()
    writer.release()

    # 用 ffmpeg 把原音频 copy 回来
    ff = _ffmpeg()
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(tmp), "-i", str(src_path),
           "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264",
           "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart", str(dst_path)]
    r = subprocess.run(cmd)
    if r.returncode != 0 or not dst_path.is_file():
        raise SystemExit("ffmpeg 混音失败（临时无音视频保留）")
    try:
        tmp.unlink()
    except Exception:
        pass
    dt = time.time() - t0
    print(f"完成：{dst_path}（{n} 帧，换脸 {swapped} 帧，{dt:.1f}s，{n/dt:.2f} fps）", flush=True)
    return n, swapped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="")
    ap.add_argument("--image", default="")
    ap.add_argument("--source", default=str(HERE / "refs" / "guiyun_face.png"))
    ap.add_argument("--out", default="")
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--max-frames", type=int, default=0, help="0=整段；先试 120 帧")
    ap.add_argument("--det-size", type=int, default=640)
    ap.add_argument("--metrics", default="", help="可选：对 --image 输出换脸前后 cosine 相似度 json")
    a = ap.parse_args()

    for p in (MODEL_DIR / "det_10g.onnx", MODEL_DIR / "w600k_r50.onnx",
              MODEL_DIR / "inswapper_128.onnx"):
        if not p.is_file():
            raise SystemExit(f"缺模型：{p}（从 hf-mirror 下载到 models/faceswap）")
    BUFFALO_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("det_10g.onnx", "w600k_r50.onnx"):
        src = MODEL_DIR / name
        dst = BUFFALO_DIR / name
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)

    app = load_app(a.det_size)
    swapper = load_swapper()
    src_face = source_face(app, Path(a.source))
    print(f"源脸：{a.source}  det={float(src_face.det_score):.3f}", flush=True)

    if a.image:
        img = cv2.imread(a.image)
        if img is None:
            raise SystemExit(f"读不到图：{a.image}")
        before = biggest_face(app, img)
        cos_before = cosine(src_face.normed_embedding, before.normed_embedding) if before else None
        out_img, did = swap_image(app, swapper, src_face, img)
        out = Path(a.out) if a.out else Path(a.image).with_name(Path(a.image).stem + "_swap.png")
        cv2.imwrite(str(out), out_img)
        after = biggest_face(app, out_img)
        cos_after = cosine(src_face.normed_embedding, after.normed_embedding) if after else None
        print(f"图：{out}  换脸={did}  cos_before={cos_before}  cos_after={cos_after}", flush=True)
        if a.metrics:
            Path(a.metrics).write_text(json.dumps({
                "source": a.source, "image": a.image,
                "cos_before": cos_before, "cos_after": cos_after, "swapped": did,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    if not a.video:
        raise SystemExit("要给 --video 或 --image")
    src = Path(a.video).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到视频：{src}")
    dst = Path(a.out) if a.out else src.with_name(src.stem + "_faceswap.mp4")
    print(f"处理视频：{src.name} -> {dst.name}", flush=True)
    process_video(app, swapper, src_face, src, dst, a.crf, a.max_frames)
    return 0


if __name__ == "__main__":
    sys.exit(main())