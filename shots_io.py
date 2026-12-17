# -*- coding: utf-8 -*-
# =============================================================================
# 小说转短剧流水线 · V2.0.0
# 作者：B站：弑神者十香  |  GitHub：canglongfei
# 版权：Copyright (c) 2026 弑神者十香（B站）/ canglongfei（GitHub）
# 许可：MIT（见 LICENSE）。请保留本品牌署名，勿去除品牌后转售。
# =============================================================================
"""读取 shots.json —— 统一「平铺 / 分块」两种写法，给出友好的格式错误。

支持：
  1) {"project": "...", "shots": [ {...}, ... ]}                     平铺（pipeline 原生）
  2) {"project": "...", "blocks": [ {"shots": [...]}, ... ]}         分块（长片分镜稿）
  3) {"project": "...", "scenes": { "SC01": {"shots": [...]}, ... }} 按场次分组
"""
import json
import zlib
from collections import Counter
from pathlib import Path


class ShotsFormatError(ValueError):
    """shots.json 结构不认识时抛出，消息直接给人看。"""


# 各家分镜工具的字段名不一样，这里统一成 pipeline 的
# duration / prompt / narration / dialogue / emotion / seed
_DUR_KEYS = ("duration", "duration_sec", "duration_seconds", "seconds", "length_sec", "时长")
_NARR_KEYS = ("narration", "narration_text", "voiceover", "voice_over",
              "voiceover_text", "text", "旁白")
_DIAL_KEYS = ("dialogue", "dialogue_text", "line", "speech", "台词")
_EMO_KEYS = ("emotion", "emotion_hint", "mood", "情绪")
_PROMPT_KEYS = ("prompt", "visual_prompt", "image_prompt", "video_prompt", "画面提示词")

# 把“低沉克制”“压抑”这类自由描述映射到配音支持的情绪
_EMO_TABLE = [
    ("愤怒", ("愤怒", "暴怒", "发火", "怒")),
    ("激动", ("激动", "亢奋", "高昂", "爆发")),
    ("悲伤", ("悲伤", "悲痛", "哀", "压抑", "低沉", "哭")),
    ("恐惧", ("恐惧", "害怕", "惊恐", "颤抖")),
    ("紧张", ("紧张", "焦急", "不安", "悬")),
    ("惊讶", ("惊讶", "震惊", "意外")),
    ("欢快", ("欢快", "开心", "喜悦", "轻松", "愉快")),
    ("温柔", ("温柔", "柔和", "亲昵", "轻声")),
    ("平静", ("平静", "冷静", "克制", "平淡", "旁白")),
]


def _first(d, keys):
    for k in keys:
        v = d.get(k)
        if v is not None and str(v).strip() != "":
            return v
    return None


def _map_emotion(raw):
    s = str(raw or "").strip()
    for canon, words in _EMO_TABLE:
        if any(w in s for w in words):
            return canon
    return "平静"


def _canonicalize(data, stem):
    """补齐 pipeline 需要的字段；种子缺失时按 project:id 生成稳定种子（可复现）。"""
    shots = [s for s in data["shots"] if isinstance(s, dict)]
    project = data.get("project") or data.get("title") or stem
    data["project"] = str(project).strip()
    out = []
    for i, s in enumerate(shots, 1):
        sid = s.get("id")
        sid = str(sid).strip() if sid is not None and str(sid).strip() else f"{i:03d}"
        try:
            dur = float(_first(s, _DUR_KEYS))
        except (TypeError, ValueError):
            dur = 5.0
        try:
            seed = int(s.get("seed"))
        except (TypeError, ValueError):
            seed = zlib.crc32(f"{data['project']}:{sid}".encode("utf-8")) % 2_000_000_000
        s["id"] = sid
        s["duration"] = max(1.0, dur)
        s["prompt"] = str(_first(s, _PROMPT_KEYS) or "").strip()
        s["narration"] = str(_first(s, _NARR_KEYS) or "").strip()
        s["dialogue"] = str(_first(s, _DIAL_KEYS) or "").strip()

        # 情绪支持三种写法：
        #   "emotion": "悲伤"                       —— 离散标签
        #   "emotion": "压抑的愤怒"                  —— 自由描述，按关键词归类
        #   "emotion": {"喜":0.1,"哀":0.8,...}       —— 八维向量
        raw_emo = _first(s, _EMO_KEYS) or s.get("emotion_vector") or s.get("emotion_vec")
        if isinstance(raw_emo, dict):
            vec = {}
            for k, v in raw_emo.items():
                try:
                    vec[str(k).strip()] = max(0.0, min(1.0, float(v)))
                except (TypeError, ValueError):
                    continue
            s["emotion_vec"] = vec
            top = max(vec.items(), key=lambda kv: kv[1])[0] if vec else "平静"
            s["emotion"] = _map_emotion(top)
        else:
            s["emotion_vec"] = None
            s["emotion"] = _map_emotion(raw_emo)
        try:
            s["strength"] = max(0.0, min(2.0, float(s.get("strength") or
                                                   s.get("emotion_strength") or 1.0)))
        except (TypeError, ValueError):
            s["strength"] = 1.0
        s["seed"] = seed
        out.append(s)
    data["shots"] = out
    return data


def _from_blocks(blocks):
    out = []
    for b in blocks or []:
        if isinstance(b, dict):
            out.extend(b.get("shots") or [])
        elif isinstance(b, list):
            out.extend(b)
    return out


def _from_scenes(scenes):
    out = []
    items = scenes.values() if isinstance(scenes, dict) else scenes or []
    for s in items:
        if isinstance(s, dict):
            if s.get("shots"):
                out.extend(s["shots"])
            elif s.get("id") and s.get("prompt"):
                out.append(s)
        elif isinstance(s, list):
            out.extend(s)
    return out


def load_shots(path) -> dict:
    p = Path(path)
    try:
        with open(p, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise ShotsFormatError(f"找不到文件：{p}")
    except json.JSONDecodeError as e:
        raise ShotsFormatError(f"{p.name} 不是合法 JSON：第 {e.lineno} 行 {e.msg}")
    if not isinstance(data, dict):
        raise ShotsFormatError(f"{p.name} 顶层必须是对象（{{...}}），实际是 {type(data).__name__}")

    shots = data.get("shots") or []
    source = "shots"
    if not shots and data.get("blocks"):
        shots = _from_blocks(data["blocks"])
        source = "blocks"
    if not shots and data.get("scenes"):
        shots = _from_scenes(data["scenes"])
        source = "scenes"
    if not shots:
        keys = ", ".join(map(str, data.keys())) or "（空对象）"
        raise ShotsFormatError(
            f"{p.name} 里找不到镜头列表。顶层字段是 [{keys}]。\n"
            "需要 {\"shots\": [...]}，或分块稿 {\"blocks\": [{\"shots\": [...]}]}。")

    bad = [s.get("id", "?") for s in shots
           if not (_first(s, _PROMPT_KEYS) if isinstance(s, dict) else None)]
    if bad:
        raise ShotsFormatError(
            f"{p.name} 里这些镜头缺少 prompt 字段：{', '.join(map(str, bad[:8]))}"
            f"{' 等' if len(bad) > 8 else ''}")

    data = _canonicalize(data, p.stem)
    ids = [s.get("id") for s in data["shots"]]
    dup = sorted(i for i, n in Counter(ids).items() if n > 1 and i is not None)
    data["_shots_source"] = source
    data["_duplicate_ids"] = dup
    return data