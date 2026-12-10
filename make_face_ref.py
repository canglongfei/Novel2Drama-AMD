# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""从角色参考图里裁一张“脸部特写”参考图，用于改善人脸一致性。

用法：
  python make_face_ref.py refs/hero.png                # -> refs/hero_face.png
  python make_face_ref.py refs/hero.png --margin 2.2 --size 768

原理：全身参考图里脸只占几十个像素，H3 很难从里面提取身份特征；
裁一张脸占大半画面的特写当第 2 张参考图（ref_image 逗号分隔），人脸稳定很多。
"""
import argparse
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
CASC_CANDS = [
    Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml",
    Path(r"G:\AIModels\Python314\pythoncore-3.14-64\Lib\site-packages\cv2\data\haarcascade_frontalface_default.xml"),
]


def load_cascade():
    for p in CASC_CANDS:
        if p.is_file():
            c = cv2.CascadeClassifier(str(p))
            if not c.empty():
                return c
    return None


def detect_face(img):
    casc = load_cascade()
    if casc is None:
        return None
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    h, w = gray.shape
    for sf, mn, ms in ((1.05, 4, max(24, w // 40)), (1.08, 3, max(16, w // 60))):
        faces = casc.detectMultiScale(gray, scaleFactor=sf, minNeighbors=mn, minSize=(ms, ms))
        if len(faces):
            return max(faces, key=lambda f: f[2] * f[3])
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default="")
    ap.add_argument("--margin", type=float, default=2.1, help="裁框相对脸框的放大倍数")
    ap.add_argument("--size", type=int, default=768)
    a = ap.parse_args()

    src = Path(a.src)
    if not src.is_absolute():
        src = HERE / src
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"读不到图片：{src}")
    H, W = img.shape[:2]

    box = detect_face(img)
    if box is None:
        # 兜底：取上三分之一居中
        side = min(W, H // 2)
        x = (W - side) // 2
        box = (x, int(H * 0.08), side, side)
        print("警告：没检测到正脸，用上半身居中裁切兜底", file=sys.stderr)
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    side = max(w, h) * a.margin
    # 脸框略微下移，把下巴/脖子带进来
    cy += side * 0.04
    x0 = int(round(cx - side / 2)); y0 = int(round(cy - side / 2))
    x1 = int(round(cx + side / 2)); y1 = int(round(cy + side / 2))
    # 贴边时平移，不缩小
    if x0 < 0: x1 -= x0; x0 = 0
    if y0 < 0: y1 -= y0; y0 = 0
    if x1 > W: x0 -= (x1 - W); x1 = W
    if y1 > H: y0 -= (y1 - H); y1 = H
    x0, y0 = max(0, x0), max(0, y0)
    crop = img[y0:y1, x0:x1]
    if crop.size == 0:
        raise SystemExit("裁切失败")
    crop = cv2.resize(crop, (a.size, a.size), interpolation=cv2.INTER_LANCZOS4)

    out = Path(a.out) if a.out else src.with_name(src.stem + "_face.png")
    if not out.is_absolute():
        out = HERE / out
    cv2.imwrite(str(out), crop)
    print(f"脸部参考图：{out}（{a.size}x{a.size}，脸框 {w}x{h}，放大 {a.margin}x）")

    # 顺手复制到 ComfyUI input，run_batch 也会自己复制，这里只是为了方便手动跑工作流
    inp = Path(r"G:\ComfyUI\ai\ComfyUI\input")
    if inp.is_dir():
        dst = inp / f"novel_ref_{out.stem}{out.suffix}"
        try:
            shutil.copy2(out, dst)
            print(f"已复制到 {dst}")
        except Exception as e:
            print(f"复制到 ComfyUI input 失败：{e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())