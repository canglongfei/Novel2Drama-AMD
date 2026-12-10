# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""把分镜里“远景/全景/全身”的人物镜头改成中近景——治脸崩。

用法：
  python fix_framing.py "G:\\ComfyUI\\剧本\\荧惑守心_第一章_分镜_分块B1.json"          # 只报告
  python fix_framing.py <目录或文件...> --write                                      # 写 *_fixed.json
  python fix_framing.py <文件> --write --inplace                                     # 直接改原文件（先备份 .bak）

判定：镜头带人物（characters 非空，或 prompt 里有 <Picture N>）且
      shot_size 含 远景/全景/全身/大全景，或 prompt 里出现 wide/long/full/medium shot。
处理：把显式远景/中景词换成 close-up；没有显式词的，在末尾补一句
      “Close-up framing, only head and chest in frame.”；再补对焦/无拖影要求。
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots_io import ShotsFormatError, load_shots  # noqa: E402
from run_batch import apply_face_guard  # noqa: E402  # 复用同一套 guard，避免两套规则打架

try:
    _CFG = json.load(open(HERE / "config.json", encoding="utf-8-sig"))
except Exception:
    _CFG = {}
_GEN = _CFG.get("generation") or {}
_DEFAULT_TARGET = ("medium close-up"
                   if int(_GEN.get("height", 0)) > int(_GEN.get("width", 0))
                   else "close-up")

WIDE_TOKENS = re.compile(
    r"\b(?:wide[ -]?(?:angle[ -]?)?shot|low[ -]?angle[ -]?shot|high[ -]?angle[ -]?shot|"
    r"long shot|full shot|full[ -]?body shot|"
    r"establishing shot|extreme long shot|master shot|medium shot)\b", re.I)
WIDE_CN = re.compile(r"远景|大全景|全景|全身")
_PERSON = re.compile(
    r"\b(?:man|woman|boy|girl|he|she|his|her|person|people|figure|face|"
    r"eyes?|hands?|feet|couple|protagonist|character)\b", re.I)


def is_character(shot):
    # 有 <Picture N> 或 prompt 里真的写了人物，才算“有脸入画”。
    # characters 字段常把“这一场有谁”都列上，连空镜也会带，不能只看它。
    p = str(shot.get("prompt", ""))
    return "<picture" in p.lower() or bool(_PERSON.search(p))


def fix_prompt(shot, target="close-up"):
    prompt = str(shot.get("prompt", "")).strip()
    new, note = apply_face_guard(prompt, has_character=True, target=target)
    return new, ([note] if note else [])


def handle(path, write, inplace, target="close-up"):
    try:
        data = load_shots(path)
    except ShotsFormatError as e:
        print(f"[跳过] {path.name}: {e}")
        return 0
    changed = []
    manual = []
    for s in data["shots"]:
        if s.get("no_face"):
            continue                  # 空镜/手部/脚部/图表：不做人脸保护
        if is_character(s):
            new, notes = fix_prompt(s, target=target)
            if notes:
                s["prompt"] = new
                changed.append((s.get("id"), "，".join(notes)))
            continue
        # prompt 里没写 <Picture> 但 characters 有人的全景镜头：不敢自动改，列出来人工看
        if s.get("characters") and (WIDE_CN.search(str(s.get("shot_size", "")))
                                    or WIDE_TOKENS.search(str(s.get("prompt", "")))):
            manual.append(s.get("id"))
    print(f"{path.name}: {len(data['shots'])} 镜，改动 {len(changed)} 个"
          + (f"，另有 {len(manual)} 个全景人物镜头建议人工改近景：{', '.join(map(str, manual[:8]))}"
             if manual else ""))
    for sid, note in changed[:12]:
        print(f"   {sid}: {note}")
    if len(changed) > 12:
        print(f"   …还有 {len(changed) - 12} 个")
    if not write or not changed:
        return len(changed)

    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if raw.get("shots"):                      # 平铺：直接写回 data 的 shots
        raw["shots"] = data["shots"]
    elif raw.get("blocks"):
        it = iter(data["shots"])
        for b in raw["blocks"]:
            b["shots"] = [next(it) for _ in (b.get("shots") or [])]

    dst = Path(path)
    if not inplace:
        dst = dst.with_name(dst.stem + "_fixed" + dst.suffix)
    else:
        shutil.copy2(path, str(path) + ".bak")
    dst.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"   -> {dst}")
    return len(changed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--write", action="store_true", help="真的写文件")
    ap.add_argument("--inplace", action="store_true", help="覆盖原文件（会先备份 .bak）")
    ap.add_argument("--target", choices=["auto", "close-up", "medium close-up"],
                    default="auto", help="改写到多近；auto=竖屏用 medium close-up，横屏用 close-up")
    a = ap.parse_args()
    target = _DEFAULT_TARGET if a.target == "auto" else a.target

    files = []
    for t in a.targets:
        p = Path(t)
        if p.is_dir():
            files += sorted(p.glob("*.json"))
        elif p.is_file():
            files.append(p)
        else:
            print(f"[跳过] 不存在：{t}")
    total = 0
    for f in files:
        total += handle(f, a.write, a.inplace, target=target)
    print(f"\n合计改动 {total} 个镜头（目标 {target}）" + ("" if a.write else "（未写文件，加 --write 生效）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())