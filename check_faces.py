# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""检查已生成镜头的人脸稳定性（脸崩体检）。

用法：
  python check_faces.py --dir "G:\\ComfyUI\\ai\\ComfyUI\\output\\novel\\荧惑守心"
  python check_faces.py shot_001.mp4 shot_002.mp4
  python check_faces.py --dir <目录> --csv faces.csv

判定依据（Haar 正脸检测，每 2 帧检一次）：
  hit_rate    有脸的帧占比。人物镜头低于 0.6 基本可以判“脸没了/糊了”
  face_w      人脸宽度占画面比例。低于 8% 的镜头几乎没有可看的脸
  jumps       相邻检出帧之间人脸位置/大小突变次数。>10 说明脸在抽
  sharp_min   人脸区域清晰度最小值（Laplacian 方差）。<50 说明糊了
"""
import argparse
import csv
import os
import sys
from pathlib import Path

import cv2
import numpy as np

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


def analyze(path, casc):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1
    boxes, sharp = [], []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % 2 == 0:
            gray = cv2.equalizeHist(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
            faces = casc.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5,
                                          minSize=(24, 24))
            if len(faces):
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                sharp.append(float(cv2.Laplacian(gray[y:y + h, x:x + w], cv2.CV_64F).var()))
                boxes.append(((x + w / 2) / W, (y + h / 2) / H, (w * h) / (W * H), w / W))
            else:
                boxes.append(None)
        idx += 1
    cap.release()

    hits = [b for b in boxes if b]
    n = len(boxes)
    jumps, losses, prev, miss = 0, 0, None, 0
    for b in boxes:
        if b is None:
            miss += 1
            if prev and miss == 3:
                losses += 1
            prev = None
            continue
        miss = 0
        if prev:
            if (abs(b[0] - prev[0]) > 0.04 or abs(b[1] - prev[1]) > 0.05
                    or abs(np.log(max(b[2], 1e-6) / max(prev[2], 1e-6))) > 0.28):
                jumps += 1
        prev = b

    med = lambda xs: float(np.median(xs)) if xs else 0.0  # noqa: E731
    p10 = float(np.percentile(sharp, 10)) if sharp else 0.0
    hit_rate = len(hits) / max(n, 1)
    face_w = med([b[3] for b in hits])
    sharp_med = med(sharp)

    score = 100.0
    if hit_rate < 0.6:
        score -= 40
    elif hit_rate < 0.85:
        score -= 15
    if face_w < 0.08:
        score -= 25
    elif face_w < 0.15:
        score -= 10
    if jumps > 10:
        score -= 15
    elif jumps > 4:
        score -= 6
    if p10 < 60:
        score -= 20
    elif p10 < 120:
        score -= 8
    score = max(0.0, min(100.0, score))

    return {
        "file": Path(path).name,
        # n 是“每 2 帧取 1”后的采样帧数，真实总帧数 = n*2；
        # 旧代码写成 n/2/fps，等于 frames/4/fps，时长少了 4 倍。
        "sec": round(n * 2 / fps, 1),
        "hit": round(hit_rate, 2),
        "face_w_pct": round(face_w * 100, 1),
        "jumps": jumps,
        "lost": losses,
        "sharp_med": round(sharp_med, 0),
        "sharp_p10": round(p10, 0),
        "score": round(score, 0),
    }


def verdict(r):
    if r["hit"] < 0.4:
        return "无脸/糊成一团"
    if r["score"] >= 85:
        return "OK"
    if r["score"] >= 65:
        return "略糊"
    return "脸崩"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--dir", default="")
    ap.add_argument("--pattern", default="shot_*.mp4")
    ap.add_argument("--csv", default="")
    ap.add_argument("--min-score", type=float, default=0, help="列出低于该分数的镜头")
    ap.add_argument("--shots", default="", help="shots.json：自动跳过 no_face 的空镜/手部/图表镜")
    a = ap.parse_args()

    skip = set()
    if a.shots:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from shots_io import load_shots
        data = load_shots(a.shots)
        skip = {str(s.get("id")) for s in data["shots"] if s.get("no_face")}
        if skip:
            print(f"（按 --shots 跳过 {len(skip)} 个 no_face 镜头）")

    casc = load_cascade()
    if casc is None:
        raise SystemExit("找不到 haarcascade 模型，无法检测人脸")

    paths = [Path(f) for f in a.files]
    if a.dir:
        paths += sorted(Path(a.dir).glob(a.pattern))
    if skip:
        paths = [p for p in paths if p.stem.replace("shot_", "") not in skip]
    if not paths:
        raise SystemExit("没有输入视频：用 --dir 或直接给文件")

    rows = []
    for p in paths:
        r = analyze(p, casc)
        if r:
            r["verdict"] = verdict(r)
            rows.append(r)

    print(f"{'镜头':<22}{'时长':>6}{'有脸帧':>8}{'脸宽%':>8}{'跳变':>6}{'丢失':>6}"
          f"{'清晰度':>9}{'p10':>7}{'评分':>7}  判定")
    for r in rows:
        print(f"{r['file']:<22}{r['sec']:>6}{r['hit']:>8}{r['face_w_pct']:>8}"
              f"{r['jumps']:>6}{r['lost']:>6}{r['sharp_med']:>9.0f}{r['sharp_p10']:>7.0f}"
              f"{r['score']:>7.0f}  {r['verdict']}")

    bad = [r for r in rows if r["score"] < 65]
    if bad:
        print(f"\n有 {len(bad)} 个镜头分数偏低，建议重跑（换 seed 或加近景）：")
        for r in bad:
            print(f"  {r['file']}  score={r['score']:.0f}  {r['verdict']}")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
            w.writeheader()
            w.writerows(rows)
        print(f"\nCSV: {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())