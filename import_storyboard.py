# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""把「别人的分镜 JSON」转成 pipeline 能直接跑的 shots.json。

适配 AStudio / 各类大模型吐出来的分镜稿，常见字段：
  title / summary / shots[] / duration_sec / shot_type / visual / camera /
  narration_text / emotion_hint / prompt / sound_effects

转换内容：
  1. project ← title（没有就用文件名）
  2. 补 style / character_ref / character.prompt（参考图绑定 + 人种锚点）
  3. id→字符串、duration 取 duration_sec、seed 缺失按 project:id 生成（可复现）
  4. narration ← narration_text、emotion ← emotion_hint（映射到配音用的 9 种情绪）
  5. 默认删掉 prompt 里的 “text / lettering / caption” 之类的画面内文字要求
     —— 否则 H3 会在画面里糊一排外国字；字幕由 assemble.py 统一烧。

用法：
  python import_storyboard.py "D:\\桌面\\荧惑守心_第一章_分镜.json" \
      --ref refs/guiyun.png --character-desc "a 36-year-old Chinese man, ..."
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots_io import load_shots  # noqa: E402

TEXT_WORDS = re.compile(
    r"\b(text|lettering|letterings|caption|captions|subtitle|subtitles|"
    r"title card|on-screen text|words on screen|labels?|labell?ed|annotations?|numerals?|digits?|handwriting)\b", re.I)

DEFAULT_STYLE = ("cinematic modern Chinese drama, contemporary urban setting, "
                 "realistic costumes, East Asian cast, natural skin texture, "
                 "soft available light, 35mm film, shallow depth of field")


def strip_text(prompt):
    """去掉“画面里出现文字”的要求，只删相关的那一小段，别把整句吃掉。"""
    if not TEXT_WORDS.search(prompt):
        return prompt, False
    segs = [s.strip() for s in re.split(r"\s*,\s*", prompt) if s.strip()]
    kept = [s for s in segs if not TEXT_WORDS.search(s)]
    new = ", ".join(kept).strip(" ,.")
    if len(new.split()) < 4:                  # 删完什么都不剩，说明整句都在讲文字
        new = TEXT_WORDS.sub("", prompt)
        new = re.sub(r"\s{2,}", " ", new).strip(" ,.")
    new = new.rstrip(".")
    if not new.lower().endswith("no text"):
        new += ". No text, no lettering."
    return new, True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default="")
    ap.add_argument("--name", default="", help="覆盖 project 名")
    ap.add_argument("--ref", default="", help="角色参考图路径（不给就用 config.character_ref）")
    ap.add_argument("--character-desc", default="", help="英文人物锚点描述")
    ap.add_argument("--style", default=DEFAULT_STYLE)
    ap.add_argument("--keep-text", action="store_true", help="保留 prompt 里的画面文字要求")
    ap.add_argument("--max-duration", type=float, default=0,
                    help="把超过这个秒数的镜头压到该值（0=不压）")
    a = ap.parse_args()

    src = Path(a.src)
    if not src.is_absolute():
        src = HERE / src
    data = load_shots(src)                    # 已经做了字段归一
    if a.name:
        data["project"] = a.name
    data["style"] = a.style

    ref = a.ref.strip()
    if ref:
        p = Path(ref)
        if not p.is_absolute():
            p = HERE / p
        if not p.is_file():
            print(f"警告：参考图不存在 {p}，生成时会退回 config 里的 character_ref",
                  file=sys.stderr)
        data["character_ref"] = ref

    desc = a.character_desc.strip()
    if desc:
        data["character"] = {"prompt": desc, "bind_in_prompt": True}

    if a.max_duration > 0:
        for s in data["shots"]:
            if s["duration"] > a.max_duration:
                s["duration"] = a.max_duration

    if not a.keep_text:
        n = 0
        for s in data["shots"]:
            s["prompt"], ch = strip_text(s["prompt"])
            n += ch
        if n:
            print(f"已去掉 {n} 个镜头的画面内文字要求")

    out = Path(a.out) if a.out else src.with_name(src.stem + "_pipeline.json")
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"写出 {out}")
    print(f"  项目 {data['project']}，{len(data['shots'])} 个镜头，"
          f"有旁白 {sum(1 for s in data['shots'] if s['narration'])} 个，"
          f"有台词 {sum(1 for s in data['shots'] if s['dialogue'])} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())