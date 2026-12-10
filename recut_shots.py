# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""把现有分镜“切碎”：慢节奏、更多镜头、每镜一句短旁白。

原理：按 22 字上限把每镜的旁白重新切句，一句一镜；同一个原始镜头切出来的
第 2、3 镜自动换成“近景/细节插入镜”的机位，避免重复画面。

用法：
  python recut_shots.py "D:\\桌面\\荧惑守心_第一章_分镜_pipeline.json" ^
      --out "D:\\桌面\\荧惑守心_第一章_细分镜.json" --max-chars 22
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots_io import load_shots  # noqa: E402

CLAUSE = re.compile(r"[^。！？!?；;…—\n]+[。！？!?；;…—]*")
PERSON = re.compile(
    r"\b(man|woman|boy|girl|he|she|his|her|person|figure|face|eyes|hand|hands|foot|feet)\b",
    re.I)

PERSON_VARIANTS = [
    " Closer medium close-up on the same moment, focus on the face and eyes, shallow depth of field.",
    " Detail insert of the same subject: hands and objects in sharp focus, background softly blurred.",
    " Same scene from a slightly different angle, slow drift, soft light on the face.",
]
THING_VARIANTS = [
    " Detail close-up of the same subject, macro texture, soft light.",
    " Same scene from a slightly different angle, slow drift, shallow depth of field.",
]


def chunk_text(text, limit):
    """按标点切成 ≤limit 字的段落（尽量在句号处断开，不硬切）。"""
    text = (text or "").strip()
    if not text:
        return []
    clauses = [m.group(0).strip() for m in CLAUSE.finditer(text) if m.group(0).strip()]
    out, buf = [], ""
    for c in clauses:
        while len(c) > limit:               # 单句超长：硬切
            if buf:
                out.append(buf)
                buf = ""
            out.append(c[:limit])
            c = c[limit:]
        if len(buf) + len(c) <= limit:
            buf += c
        else:
            out.append(buf)
            buf = c
    if buf:
        out.append(buf)
    return [x.strip() for x in out if x.strip()]


def variant(prompt, k, has_person):
    if k == 0:
        return prompt
    v = (PERSON_VARIANTS if has_person else THING_VARIANTS)[
        (k - 1) % len(PERSON_VARIANTS if has_person else THING_VARIANTS)]
    return prompt.rstrip().rstrip(".") + "." + v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default="")
    ap.add_argument("--max-chars", type=int, default=22)
    ap.add_argument("--max-dur", type=float, default=5.0)
    ap.add_argument("--min-dur", type=float, default=4.0)
    ap.add_argument("--person-mode", choices=["keep", "split"], default="keep",
                    help="人物镜是否切碎：keep=一镜到底（默认，避免同场戏换 seed/景别导致换脸）；split=旧行为")
    ap.add_argument("--preview", default="", help="顺便写一份人看的 md")
    a = ap.parse_args()

    src = Path(a.src)
    if not src.is_absolute():
        src = HERE / src
    data = load_shots(src)
    data["project"] = data["project"] + "_细分镜"

    shots_out = []
    nid = 0
    for s in data["shots"]:
        has_person = bool(PERSON.search(s.get("prompt", "")))
        # 人物镜默认一镜到底：同场戏再切就会换 seed/景别，观众会看到“换脸/忽大忽小”
        keep_person = has_person and a.person_mode == "keep"
        chunks = ([s.get("narration", "")] if keep_person
                  else (chunk_text(s.get("narration", ""), a.max_chars) or [""]))
        base_prompt = s.get("prompt", "")
        for k, chunk in enumerate(chunks):
            nid += 1
            prompt = base_prompt if keep_person else variant(base_prompt, k, has_person)
            if has_person and "sharp focus" not in prompt.lower():
                prompt = prompt.rstrip().rstrip(".") + ". Face clearly visible, sharp focus on the face, no motion blur."
            dur = a.max_dur if keep_person else (a.min_dur if (not chunk or len(chunk) <= 12) else a.max_dur)
            new = dict(s)
            new["id"] = f"{nid:03d}"
            new["duration"] = dur
            new["seed"] = int(s.get("seed", 100) or 100) + (0 if keep_person else k * 13)
            new["prompt"] = prompt
            new["narration"] = chunk
            new["dialogue"] = ""            # 切碎后台词统一并到旁白，避免一镜两轨
            shots_out.append(new)

    data["shots"] = shots_out
    out = Path(a.out) if a.out else src.with_name(src.stem + "_细分镜.json")
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"写出 {out}")
    print(f"  {len(shots_out)} 个镜头（原 {len(data.get('_orig_count', [])) or '—'}）"
          f"，平均旁白 {sum(len(x['narration']) for x in shots_out) / max(len(shots_out), 1):.1f} 字")

    if a.preview:
        lines = [f"# {data['project']} 镜头表（{len(shots_out)} 镜）", "",
                 "| # | 秒 | 旁白 | 画面（截断） |", "|---|---|---|---|"]
        for x in shots_out:
            lines.append(f"| {x['id']} | {x['duration']:.0f} | {x['narration']} | "
                         f"{x['prompt'][:70].replace('|', '/')} |")
        Path(a.preview).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  预览 {a.preview}")
    return 0


if __name__ == "__main__":
    sys.exit(main())