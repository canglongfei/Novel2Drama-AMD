# -*- coding: utf-8 -*-
# =============================================================================
# 小说转短剧流水线 · V2.0.0
# 作者：B站：弑神者十香  |  GitHub：canglongfei
# 版权：Copyright (c) 2026 弑神者十香（B站）/ canglongfei（GitHub）
# 许可：MIT（见 LICENSE）。请保留本品牌署名，勿去除品牌后转售。
# =============================================================================
"""
Novel -> short-drama batch runner for ComfyUI + MiniMax H3 Ref2VA.

Usage:
  C:\\ComfyUI\\ai\\python_embeded\\python.exe run_batch.py --shots shots.example.json
  ... --dry-run
  ... --start 2 --end 3

It builds an API workflow from config.json, queues one shot at a time,
waits for completion, moves the result to output/novel/<project>/shot_XXX.mp4,
and checks GPU temperature between shots.
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots_io import ShotsFormatError, load_shots  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def log(msg, logfile=None):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    if logfile:
        with open(logfile, "a", encoding="utf-8") as f:
            f.write(line + "\n")


class JsonlLog:
    """可选的 JSONL 结构化日志（纯标准库，追加写）。

    每行一个 JSON 对象：{"ts": ISO8601, "event": ..., ...}，UTF-8 编码。
    仅在构造时给了 path 才启用；任何 IO 错误只向 stderr 告警一次，
    绝不影响主流程，也绝不改变现有 log() 的输出。
    """

    def __init__(self, path=""):
        self.path = str(path) if path else ""
        self.enabled = bool(self.path)
        self._fh = None
        self._warned = False

    def _warn_once(self, msg):
        if not self._warned:
            self._warned = True
            print(f"警告：{msg}", file=sys.stderr, flush=True)

    def _open(self):
        if self._fh is not None:
            return
        try:
            p = Path(self.path)
            if str(p.parent) not in ("", "."):
                p.parent.mkdir(parents=True, exist_ok=True)
            self._fh = p.open("a", encoding="utf-8")
        except OSError as exc:
            self._warn_once(f"JSONL 日志无法写入 {self.path}：{exc}")
            self._fh = None

    def emit(self, event, **fields):
        """追加一条事件；未启用或 IO 失败时静默返回（IO 失败只告警一次）。"""
        if not self.enabled:
            return
        self._open()
        if self._fh is None:
            return
        payload = {"ts": datetime.now().astimezone().isoformat(), "event": event}
        payload.update(fields)
        try:
            self._fh.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
            self._fh.flush()
        except OSError as exc:
            self._warn_once(f"JSONL 日志写入失败 {self.path}：{exc}")
            self.close()

    def close(self):
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None


def http_json(url, data=None, timeout=30):
    body = None
    headers = {"Content-Type": "application/json"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def free_comfy_memory(base_url):
    """批量结束后让 ComfyUI 卸载模型/释放内存，避免 24h 占满 64G。"""
    try:
        req = urllib.request.Request(
            base_url.rstrip("/") + "/free",
            data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True
    except Exception:
        return False


def snap_length(duration, fps):
    frames = max(5, int(round(float(duration) * fps)))
    # H3 valid lengths: 5, 22, 39, 56 ... (17k+5)
    return 5 + 17 * max(0, (frames - 5 + 16) // 17)


def free_gb(path):
    """返回磁盘剩余 GB；路径不存在时退到其父目录。"""
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(str(p)).free / (1024 ** 3)
    except Exception:
        return -1.0


def read_gpu_temp(probe):
    if not probe or not os.path.isfile(probe):
        return None
    try:
        out = subprocess.run([probe], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return None
    vals = []
    for line in out.splitlines():
        if line.startswith("Gpu|"):
            parts = line.split("|")
            if len(parts) >= 4:
                try:
                    v = float(parts[3])
                    if v > 0:
                        vals.append(v)
                except ValueError:
                    pass
    return max(vals) if vals else None


def wait_cool(config, logf):
    g = config.get("guard", {})
    if not g.get("enabled", True):
        return
    probe = g.get("probe")
    pause = float(g.get("pause_temp", 88))
    resume = float(g.get("resume_temp", 75))
    max_wait = float(g.get("max_wait_sec", 1800))
    temp = read_gpu_temp(probe)
    if temp is None:
        log("温度传感器不可读（需要管理员运行 TempGuard），本轮跳过温度等待", logf)
        return
    if temp < pause:
        return
    log(f"GPU {temp:.1f}C >= {pause}C，【GPU过热暂停】排队等待，降到 {resume}C 自动继续...", logf)
    waited = 0.0
    next_report = 0.0
    while True:
        time.sleep(30)
        waited += 30
        temp = read_gpu_temp(probe)
        if temp is None or temp <= resume:
            log(f"【GPU过热暂停解除】GPU 降到 {temp}C，继续生成", logf)
            return
        if waited >= max_wait:
            log(f"【GPU过热超时】已停止整批，请人工降温后用 --start 续跑"
                f"（已等待 {waited:.0f}s，上限 {max_wait:.0f}s，当前 {temp:.1f}C）", logf)
            return 2
        if waited >= next_report:
            log(f"【GPU过热暂停】等待降温：{temp:.1f}C（已等待 {waited:.0f}s / 上限 {max_wait:.0f}s）", logf)
            next_report += 120


# 这些“柔光/胶片”词是朦胧感的直接来源：H3 会老老实实拍柔、拍浅景深
_SOFT_WORDS = re.compile(
    r"\b(soft (?:window |available |natural )?light|shallow depth of field|"
    r"film grain|35mm film|dreamy|hazy|misty|soft focus)\b[,\s]*", re.I)

# 已经是近景的写法：有这些词就不再硬塞取景句（避免把手部特写也改成“头胸入画”）
_CLOSEUP_WORDS = re.compile(r"\b(?:medium close-up|close-up|extreme close-up|face fills)\b", re.I)

# 和“脸要清楚”直接冲突的词：只在强制改近景时删掉
_CONTRADICT_FACE = re.compile(r"\bonly silhouettes? visible\b[,\s]*", re.I)


def sharpen_style(style):
    """把风格串里的柔光/胶片词去掉，补上“锐、细节、深景深”。"""
    s = _SOFT_WORDS.sub("", style or "")
    s = re.sub(r"\s*,\s*", ", ", s).strip(" ,.")
    if "crisp" not in s.lower():
        s = (s + ", " if s else "") + "crisp focus, natural detail, deep focus"
    return s


_WIDE_WORDS = re.compile(
    r"\b(?:wide[ -]?(?:angle[ -]?)?shot|low[ -]?angle[ -]?shot|high[ -]?angle[ -]?shot|"
    r"long shot|full shot|full[ -]?body shot|"
    r"establishing shot|extreme long shot|master shot|medium shot)\b", re.I)

# 人物词：用来判断“这一镜有没有人”，决定是否补身份锚点/跑人脸保护。
_PERSON_WORDS = re.compile(
    r"\b(?:man|woman|boy|girl|he|she|his|her|him|person|people|figure|face|"
    r"eyes?|hands?(?![\w-])|feet|couple|protagonist|character)\b", re.I)


def _ref_descriptions(config, ref_names):
    """按参考图顺序取人物描述。

    shots.json 可写：
      "characters": [
        {"ref": "refs/hero_male.png", "prompt": "36-year-old Chinese man ..."},
        {"ref": "refs/hero.png",   "prompt": "22-year-old Chinese woman ..."}
      ]
    没写 characters 时退回 config.character（只有第 1 张有描述，第 2 张用通用句）。
    """
    by_stem = {}
    for c in (config.get("characters") or []):
        if not isinstance(c, dict):
            continue
        ref = c.get("ref") or c.get("ref_image") or c.get("image") or ""
        desc = str(c.get("prompt") or c.get("desc") or "").strip()
        if ref and desc:
            by_stem[Path(str(ref)).stem.lower()] = desc
    out = []
    for name in ref_names:
        stem = Path(str(name)).stem.lower()
        if stem.startswith("novel_ref_"):
            stem = stem[len("novel_ref_"):]
        out.append(by_stem.get(stem, ""))
    if not any(out):
        base = str((config.get("character") or {}).get("prompt") or "").strip()
        out = [base] + [""] * (len(ref_names) - 1)
    return out


def inject_character_anchors(config, prompt, ref_names):
    """给每张参考图补 <Picture N> 身份锚点。

    旧逻辑只在 len(ref_names)==1 时补 <Picture 1>；双人镜头（2 张图）且 prompt
    没手写锚点时，两张都不注入，H3 就自由发挥。现在逐张补，单/双人都覆盖。
    """
    ch = config.get("character") or {}
    if not ch.get("bind_in_prompt", True):
        return prompt
    if not _PERSON_WORDS.search(prompt):
        return prompt                  # 空镜/道具镜不掺和
    low = prompt.lower()
    prefix = []
    for i, desc in enumerate(_ref_descriptions(config, ref_names), 1):
        if f"<picture {i}>" in low:
            continue
        if desc:
            prefix.append(f"<Picture {i}> is {desc}.")
        else:
            prefix.append(f"<Picture {i}> is a character reference; keep the same "
                          f"face, hair and costume as <Picture {i}>.")
    if not prefix:
        return prompt
    return " ".join(prefix) + " " + prompt


def _promote_subject(text):
    """把“场景在前、人物在后”的句子改成人物在前。

    例：a dark living room, …, a man standing at the edge of the light
        → a man standing at the edge of the light in a dark living room, …
    否则 H3 会把“Close-up of a dark living room”真的拍成房间特写，脸还是小。
    """
    pm = re.search(
        r"\b(?:a|an|the)\s+(?:\d+-year-old\s+)?(?:Chinese\s+)?"
        r"(?:man|woman|boy|girl|person|figure)\b[^,.]*", text, re.I)
    if not pm or pm.start() == 0:
        return text
    person = pm.group(0).strip()
    before = text[:pm.start()].strip().rstrip(",").strip()
    rest = text[pm.end():].strip().lstrip(",").strip()
    if not before:
        return text
    joined = f"{person} in {before}"
    if rest:
        joined += ", " + rest
    return joined


def apply_face_guard(prompt, has_character=True, target="close-up"):
    """人脸保护：远景/中景镜头改写成近景，并补取景边界与对焦要求。

    H3 在远景+大动作下脸只有十几像素，必糊；但“近景”要多近跟画幅有关：
      横屏 768×512：close-up 实测 100 分（medium close-up 只有 85）
      竖屏 576×1024：close-up 会把脸顶出画面（54 分），medium close-up 才是 100 分
    所以 target 由 build_prompt 按横/竖屏传进来。
    返回 (新 prompt, 改动说明)；没改动时说明为空串。
    """
    notes = []
    if not has_character:
        return prompt, ""              # 空镜/星空/道具镜头不掺和
    target = target if target in ("close-up", "medium close-up") else "close-up"
    Target = target[0].upper() + target[1:]
    new = prompt
    if target == "medium close-up":
        # 竖屏：把裸 close-up 统一降一档，避免 51% 脸宽 / 50% 检出 / 54 分
        def _downgrade(m):
            pre = new[:m.start()].lower()
            if pre.endswith("medium ") or pre.endswith("extreme "):
                return m.group(0)
            return "Medium close-up" if m.group(0)[0].isupper() else "medium close-up"
        new = re.sub(r"\bclose-up\b", _downgrade, new, flags=re.I)
    m = _WIDE_WORDS.search(new)
    n = 0
    if m:
        before = new[:m.start()]
        after = re.sub(r"^\s*(?:of\s+)?", "", new[m.end():], flags=re.I)
        after = _promote_subject(after)
        new = before + Target + " of " + after
        n = 1
        new, k = _WIDE_WORDS.subn(target, new)
        n += k
        notes.append(f"远景/中景→{target} x{n}")
    low = new.lower()
    add = []
    if n:
        if "only head and chest" not in low and "face fills" not in low:
            add.append("Only head and chest in frame.")
            notes.append("补 only head and chest")
        new, k = _CONTRADICT_FACE.subn("", new)
        if k:
            notes.append(f"删剪影词 x{k}")
    elif not _CLOSEUP_WORDS.search(new):
        # 连景别词都没有（例：Low angle shot of …）→ 直接补近景机位
        add.append(f"{Target} framing, only head and chest in frame.")
        notes.append(f"补 {target} 机位")
        new, k = _CONTRADICT_FACE.subn("", new)
        if k:
            notes.append(f"删剪影词 x{k}")
    low = new.lower()
    if "sharp focus" not in low or "no motion blur" not in low:
        add.append("Face clearly visible, sharp focus on the face, no motion blur.")
        notes.append("补对焦/无拖影")
    if add:
        new = new.rstrip()
        if not new.endswith((".", "!", "?")):
            new += "."
        new += " " + " ".join(add)
    return new, "，".join(notes)


def _video_frames(path, fps):
    try:
        import av
        with av.open(str(path)) as c:
            v = c.streams.video[0]
            if v.frames:
                return int(v.frames)
            if c.duration:
                return int(round(float(c.duration) / 1e6 * fps))
    except Exception:
        pass
    return int(round(5 * fps))


def build_prompt(config, shot, ref_names, prev_video=None, context_len=22, logf=None, nonce=""):
    """ref_names: ComfyUI input 里的参考图文件名列表（1~3 张）。"""
    m = config["models"]
    g = config["generation"]
    length = int(shot.get("length") or snap_length(shot.get("duration", 5), g["fps"]))
    seed = int(shot.get("seed") or random.randint(0, 2**31 - 1))
    prompt = shot["prompt"]

    # 顺序很重要：先补 <Picture N> 身份锚点，再跑人脸保护。
    # 反过来的话，没手写锚点的镜头（含双人镜头）会同时漏掉锚点和 guard（006 的坑）。
    # no_face=true 的空镜/手部/脚部/图表镜头：既不补人物锚点，也不跑人脸保护，
    # 否则 H3 会被“Face clearly visible”硬拽出不该有的脸。
    if shot.get("no_face"):
        if logf:
            log(f"镜头 {shot['id']} no_face：跳过人物锚点/人脸保护", logf)
    else:
        prompt = inject_character_anchors(config, prompt, ref_names)
        if g.get("face_guard", True):
            target = ("medium close-up"
                      if int(g.get("height", 0)) > int(g.get("width", 0)) else "close-up")
            prompt, note = apply_face_guard(
                prompt, has_character=bool(_PERSON_WORDS.search(prompt)), target=target)
            if note and logf:
                log(f"镜头 {shot['id']} 人脸保护：{note}", logf)
    shot["prompt"] = prompt

    p = {
        "1": {"class_type": "OTUNetLoaderW8A8", "inputs": {
            "unet_name": m["diffusion"],
            "weight_dtype": "default",
            "model_type": "flux2",
            "on_the_fly_quantization": False,
            "enable_convrot": True,
            "lora_mode": "None",
        }},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": m["clip"], "type": "minimax", "device": "default"
        }},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": m["video_vae"]}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": m["audio_vae"]}},
        "5": {"class_type": "LoraLoaderBypassModelOnly", "inputs": {
            "model": ["1", 0], "lora_name": m["lora"], "strength_model": g["lora_strength"]
        }},
        "6": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "clip": ["2", 0],
            "vae": ["3", 0],
            "audio_vae": ["4", 0],
            "prompt": prompt,
            "width": g["width"],
            "height": g["height"],
            "length": length,
            "ref_image_size": g.get("ref_image_size", "match"),
        }},
        "8": {"class_type": "KSampler", "inputs": {
            "model": ["5", 0],
            "seed": seed,
            "steps": g["steps"],
            "cfg": g["cfg"],
            "sampler_name": g["sampler"],
            "scheduler": g["scheduler"],
            "positive": ["6", 0],
            "negative": ["6", 0],
            "latent_image": ["6", 1],
            "denoise": 1.0,
        }},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["8", 0], "vae": ["4", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {
            "images": ["9", 0], "audio": ["10", 0], "fps": g["fps"],
            "bit_depth": 8, "color_space": "sRGB", "codec": "h264"
        }},
        "12": {"class_type": "SaveVideo", "inputs": {
            "video": ["11", 0],
            "filename_prefix": (f"video/novel/{shot['_project']}/shot_{shot['id']}"
                                + (f"_{nonce}" if nonce else "")),
            "format": "auto",
        }},
    }
    # H3 SLA Attention（ROCm fork）：放在 LoRA 之后、采样器之前。
    # 块稀疏注意力，sparsity_ratio=0.85 与 LightX2V/SLA turbo LoRA 对齐；0.90 更快。
    sla = g.get("sla") or {}
    if sla.get("enabled"):
        p["23"] = {"class_type": "H3SLAAttentionROCM", "inputs": {
            "model": ["5", 0],
            "sparsity_ratio": float(sla.get("sparsity_ratio", 0.85)),
            "block_size": str(sla.get("block_size", "64")),
            "min_seq_len": int(sla.get("min_seq_len", 8192)),
            "dense_last_steps": int(sla.get("dense_last_steps", 0)),
            "protect_audio": bool(sla.get("protect_audio", True)),
            "enabled": True,
            "dense_steps": str(sla.get("dense_steps", "")),
            "dense_backend": str(sla.get("dense_backend", "auto")),
            "disable_fp16_accum": bool(sla.get("disable_fp16_accum", True)),
            "stabilize_motion": bool(sla.get("stabilize_motion", False)),
            "h3_cache": bool(sla.get("h3_cache", False)),
            "reference_protection": bool(sla.get("reference_protection", False)),
            "enable_dense_layers": bool(sla.get("enable_dense_layers", False)),
            "dense_layers": str(sla.get("dense_layers", "22,24,31-36,38-42,49")),
            "exact_audio_queries": bool(sla.get("exact_audio_queries", False)),
            "key_grouping": str(sla.get("key_grouping", "off")),
        }}
        p["8"]["inputs"]["model"] = ["23", 0]

    # RDNA3 Flash Attention：gfx1100 专用 Triton FA2，接在 LoRA（或 SLA）之后、采样器之前。
    if g.get("rdna3fa"):
        base_model = ["23", 0] if sla.get("enabled") else ["5", 0]
        p["24"] = {"class_type": "ApplyRDNA3FlashAttention",
                   "inputs": {"model": base_model}}
        p["8"]["inputs"]["model"] = ["24", 0]

    # 跨镜头接力：把上一镜的尾帧+尾音喂给 H3 Motion Context，
    # 让动作/声音在切镜处接着走（face/identity 不容易突然变样）。
    if prev_video:
        nframes = _video_frames(prev_video, g["fps"])
        skip = max(0, nframes - context_len)
        p["20"] = {"class_type": "VHS_LoadVideoPath", "inputs": {
            "video": str(prev_video).replace("\\", "/"),
            "force_rate": 0, "custom_width": 0, "custom_height": 0,
            "frame_load_cap": context_len, "skip_first_frames": skip,
            "select_every_nth": 1, "format": "None",
        }}
        p["21"] = {"class_type": "MiniMaxH3MotionContext", "inputs": {
            "conditioning": ["6", 0],
            "vae": ["3", 0],
            "latent": ["6", 1],
            "context_length": str(context_len),
            "audio_context_length": 18,
            "hold": "pinned",
            "geiru_drop": False,
            "sound_release": 12,
            "context_frames": ["20", 0],
            "audio_vae": ["4", 0],
            "context_audio": ["20", 2],
        }}
        p["8"]["inputs"]["positive"] = ["21", 0]
        p["8"]["inputs"]["negative"] = ["21", 0]
        p["8"]["inputs"]["latent_image"] = ["21", 2]
        p["22"] = {"class_type": "MiniMaxH3MotionContextTrim",
                   "inputs": {"images": ["9", 0], "trim_frames": ["21", 1]}}
        p["11"]["inputs"]["images"] = ["22", 0]

    # 多人物参考图：第 1 张接节点 7，第 2/3 张接 13/14；API 提交必须用 ref_images 字典
    for i, name in enumerate(ref_names):
        nid = "7" if i == 0 else str(12 + i)
        p[nid] = {"class_type": "LoadImage", "inputs": {"image": name}}
    p["6"]["inputs"]["ref_images"] = {f"ref_image_{i}": ["7" if i == 0 else str(12 + i), 0]
                                      for i in range(len(ref_names))}
    return p, seed, length


# 本次批次实际使用的 novel_ref_* 文件名集合；批次结束时据此清理 input 下陈旧参考图。
_USED_REFS = set()


def ensure_refs(config, shot, logf, allow_missing=False):
    """支持多张参考图：character_ref / ref_image 可以是逗号分隔列表。
    返回 ComfyUI input 里的文件名列表，最多 3 张。"""
    comfy_input = Path(config["comfy_root"]) / "input"
    comfy_input.mkdir(parents=True, exist_ok=True)
    ref = shot.get("ref_image") or config.get("character_ref")
    if not ref:
        raise RuntimeError("没有参考图： shots.json 里既没有 ref_image，config 里也没有 character_ref")
    names = [x.strip() for x in str(ref).replace(";", ",").split(",") if x.strip()]
    names = names[:3]
    out = []
    for name in names:
        p = Path(name)
        if not p.is_absolute():
            p = HERE / p
        if not p.is_file():
            log(f"警告：参考图不存在，跳过 {p}", logf)
            continue
        # If the file is already inside ComfyUI/input, use its relative path.
        try:
            rel = p.resolve().relative_to(comfy_input.resolve())
            used = str(rel).replace("\\", "/")
            out.append(used)
            if Path(used).name.startswith("novel_ref_"):
                _USED_REFS.add(used)
            continue
        except ValueError:
            pass
        # 复制为稳定文件名（novel_ref_<名>.png），内容变化时按修改时间重新复制
        dst = comfy_input / f"novel_ref_{p.stem}{p.suffix}"
        if (not dst.exists()) or dst.stat().st_mtime != p.stat().st_mtime:
            shutil.copy2(p, dst)
        _USED_REFS.add(dst.name)
        out.append(dst.name)
    if not out and allow_missing:
        log("警告：dry-run 模式下参考图缺失，使用占位名继续预检", logf)
        _USED_REFS.add("novel_ref_missing.png")
        return ["novel_ref_missing.png"]
    if not out:
        raise RuntimeError("没有任何可用的参考图（所有参考图文件都缺失）")
    return out


def cleanup_refs(comfy_input, used_names, logf):
    """清理 ComfyUI/input 下本批次未使用的陈旧 novel_ref_* 参考图。

    只删除前缀为 novel_ref_ 的普通文件（非递归、不碰其他文件），返回删除数量。
    """
    comfy_input = Path(comfy_input)
    if not comfy_input.is_dir():
        return 0
    used = set(used_names or ())
    removed = 0
    for f in comfy_input.glob("novel_ref_*"):
        if not f.is_file() or f.name in used:
            continue
        try:
            f.unlink()
            removed += 1
        except OSError as exc:
            log(f"警告：清理陈旧参考图失败 {f.name}：{exc}", logf)
    if removed:
        log(f"已清理 {removed} 个陈旧 novel_ref_* 参考图", logf)
    return removed


def submit(config, prompt, logf):
    url = config["comfy_url"].rstrip("/")
    try:
        r = http_json(url + "/prompt", {"prompt": prompt, "client_id": "novel-pipeline"})
        return r["prompt_id"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"ComfyUI 拒绝任务: HTTP {e.code}\n{detail}")


def _prompt_in_queue(url, prompt_id):
    """返回 (in_queue, queue_ok)：queue_ok=False 表示 /queue 不可用。"""
    try:
        q = http_json(url + "/queue", timeout=10)
    except Exception:
        return False, False
    for key in ("queue_running", "queue_pending"):
        for item in q.get(key) or []:
            pid = item.get("prompt_id") if isinstance(item, dict) else item
            if pid == prompt_id:
                return True, True
    return False, True


def _wait_queue_cleared(config, prompt_id, logf, timeout=30.0):
    """超时中断后，确认该 prompt_id 从 ComfyUI /queue 消失再返回；/queue 不可用则退化短暂等待。"""
    url = config["comfy_url"].rstrip("/")
    t0 = time.time()
    log(f"等待队列清空…{prompt_id}", logf)
    while time.time() - t0 < timeout:
        in_queue, ok = _prompt_in_queue(url, prompt_id)
        if not ok:
            log("等待队列清空…/queue 不可用，退化为短暂等待", logf)
            time.sleep(0.8)
            return
        if not in_queue:
            log("等待队列清空…该 prompt 已不在队列中", logf)
            return
        time.sleep(0.5 + random.random() * 0.5)
    log(f"等待队列清空…{timeout:.0f}s 后 {prompt_id} 仍在队列，不再等待", logf)


def wait_done(config, prompt_id, logf):
    url = config["comfy_url"].rstrip("/")
    poll = float(config.get("guard", {}).get("poll_sec", 5))
    timeout = float(config.get("guard", {}).get("shot_timeout_sec", 1500))
    t0 = time.time()
    while True:
        if time.time() - t0 > timeout:
            try:
                http_json(url + "/interrupt", {})
            except Exception:
                pass
            _wait_queue_cleared(config, prompt_id, logf)
            raise TimeoutError(f"超过 {timeout:.0f}s 未完成，已发送 /interrupt")
        time.sleep(poll)
        try:
            hist = http_json(f"{url}/history/{prompt_id}", timeout=15)
        except Exception:
            continue
        if prompt_id not in hist:
            continue
        e = hist[prompt_id]
        st = e.get("status", {})
        if st.get("status_str") == "error":
            for m in st.get("messages", []):
                if m[0] == "execution_error":
                    d = m[1]
                    raise RuntimeError(
                        f"节点 {d.get('node_id')} {d.get('node_type')}: {d.get('exception_message')}")
            raise RuntimeError("ComfyUI 返回 error")
        if st.get("completed") or st.get("status_str") == "success":
            return e


def collect_output(config, shot, logf, nonce=""):
    root = Path(config["comfy_root"])
    src_dir = root / "output" / "video" / "novel" / shot["_project"]
    files = sorted(src_dir.glob(f"shot_{shot['id']}_*.mp4"), key=os.path.getmtime)
    if not files:
        raise RuntimeError(f"没有找到输出文件: {src_dir}\\shot_{shot['id']}_*.mp4")

    def pick_nonempty(cands):
        for f in reversed(cands):
            try:
                size = f.stat().st_size
            except OSError:
                size = -1
            if size > 0:
                return f
            log(f"警告：{f.name} 大小为 0（可能是半成品），继续找候选", logf)
        return None

    if nonce:
        # 本次带 nonce：优先匹配文件名含该 nonce 的产物，避免取到上一次残留/半成品
        matched = [f for f in files if nonce in f.name]
        if matched:
            src = pick_nonempty(matched)
            if src is None:
                log("警告：文件名含本次 nonce 的产物均为空，回退取 mtime 最新可用产物", logf)
                src = pick_nonempty(files)
        else:
            log(f"警告：未找到文件名含本次 nonce 的输出，回退按 mtime 最新选取", logf)
            src = pick_nonempty(files)
    else:
        src = pick_nonempty(files)
    if src is None:
        raise RuntimeError(f"输出文件均为空（0 字节）：{src_dir}\\shot_{shot['id']}_*.mp4")
    dst_dir = Path(config["paths"]["output"]) / shot["_project"]
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / f"shot_{shot['id']}.mp4"
    if dst.exists():
        dst.unlink()
    shutil.move(str(src), str(dst))
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="shots.example.json")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--profile", default="",
                    help="硬件档位：rdna3_high|rdna3_mid|rdna3_low|nvidia_infra（默认读 config.hardware.profile）")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=0, help="0 = all")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-guard", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--width", type=int, default=0, help="覆盖分辨率宽（清晰度）")
    ap.add_argument("--height", type=int, default=0, help="覆盖分辨率高（清晰度）")
    ap.add_argument("--steps", type=int, default=0, help="覆盖采样步数（清晰度）")
    ap.add_argument("--lora", type=float, default=0, help="覆盖 LoRA 强度（1.0 默认，0.85 脸更稳）")
    ap.add_argument("--chain", action="store_true", help="跨镜头接力（Motion Context）：上一镜尾帧/尾音接进下一镜")
    ap.add_argument("--chain-context", type=int, default=22, help="接力帧数：5/22/39/56")
    ap.add_argument("--sla", type=float, nargs="?", const=0.85, default=None,
                    help="启用 H3 SLA 块稀疏注意力（ROCm 节点），可选 sparsity_ratio："
                         "0.85 与 turbo LoRA 对齐（默认），0.90 更快")
    ap.add_argument("--identity-seed", type=int, default=0,
                    help="强制所有镜头用同一个 seed（同场戏保脸；0=用 shots.json 里的 seed）")
    ap.add_argument("--rdna3fa", action="store_true",
                    help="启用 RDNA3 Flash Attention（gfx1100 专用 Triton FA2，接在 LoRA 之后、采样器之前）")
    ap.add_argument("--allow-big-batch", action="store_true",
                    help="解除批次保护：默认 5s 镜头最多 2 镜、其他最多 5 镜，避免一次跑完整片")
    ap.add_argument("--keep-loaded", action="store_true",
                    help="批次结束后不调用 /free 卸载模型（默认会释放内存，给系统留空间）")
    ap.add_argument("--log-json", default="",
                    help="可选：把结构化事件以 JSONL 写入指定路径（UTF-8，逐行追加；默认关闭）")
    ap.add_argument("--no-face-guard", action="store_true",
                    help="关闭人脸保护（不把远景改写成中近景、不补对焦提示）")
    args = ap.parse_args()

    jlog = JsonlLog(args.log_json)
    t_batch = time.time()
    stats = {"project": "", "done": 0, "failed": 0}
    rc = 2
    try:
        rc = _run_batch(args, jlog, stats, t_batch)
        return rc
    finally:
        jlog.emit("batch_end", project=stats["project"], done=stats["done"],
                  failed=stats["failed"],
                  elapsed_sec=round(time.time() - t_batch, 3), exit_code=rc)
        jlog.close()


def _run_batch(args, jlog, stats, t_batch):
    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = HERE / cfg_path
    config = json.load(open(cfg_path, encoding="utf-8-sig"))
    prof_name = args.profile or (config.get("hardware") or {}).get("profile")
    if prof_name:
        try:
            import hw_profile
            prof = hw_profile.apply_profile(config, prof_name)
            print("硬件档位：{0} — {1}".format(prof_name, prof.get("description", "")), flush=True)
        except Exception as exc:
            print("【硬件档位】加载失败：{0}".format(exc), file=sys.stderr, flush=True)
            return 2
    gen = config.setdefault("generation", {})
    if args.width:
        gen["width"] = args.width
    if args.height:
        gen["height"] = args.height
    if args.steps:
        gen["steps"] = args.steps
    if args.lora:
        gen["lora_strength"] = args.lora
    if args.sla is not None:
        gen["sla"] = {"enabled": True, "sparsity_ratio": float(args.sla)}
    if args.rdna3fa:
        gen["rdna3fa"] = True

    shots_path = Path(args.shots)
    if not shots_path.is_absolute():
        shots_path = HERE / shots_path
    try:
        data = load_shots(shots_path)
    except ShotsFormatError as e:
        print(f"【shots.json 格式不对】{e}", file=sys.stderr, flush=True)
        return 2
    project = data.get("project") or shots_path.stem
    shots = data["shots"]
    if data.get("_shots_source") == "blocks":
        print(f"（分块分镜稿：已合并 blocks 里的 {len(shots)} 个镜头）", flush=True)
    if data.get("_duplicate_ids"):
        print(f"警告：镜头 id 有重复 {data['_duplicate_ids'][:5]}，后面的会覆盖前面的产物", flush=True)
    if data.get("character_ref"):
        cr = data["character_ref"]
        if isinstance(cr, (list, tuple)):
            cr = ",".join(str(x) for x in cr)
        config["character_ref"] = ",".join(
            (x if ("/" in x or "\\" in x or Path(x).is_absolute()) else f"refs/{x}")
            for x in str(cr).split(",") if x.strip())
    if data.get("character"):
        config["character"] = dict(data["character"])
    if data.get("characters"):
        config["characters"] = list(data["characters"])
    if args.end:
        shots = shots[args.start - 1:args.end]
    else:
        shots = shots[args.start - 1:]
    if args.identity_seed:
        for s in shots:
            s["seed"] = int(args.identity_seed)
    # 结构化日志：批次开始（IO 失败只告警一次，不影响主流程）
    stats["project"] = project
    jlog.emit("batch_start", project=project, total=len(shots), start=args.start,
              end=args.end, profile=prof_name, wall_time=round(time.time() - t_batch, 3))
    # 批次保护：用户明确要求“只跑 3~5 镜；5s 镜头只跑 2 镜”，禁止再一把梭整片。
    if not args.dry_run and not args.allow_big_batch:
        durs = [float(s.get("duration", 5)) for s in shots]
        hw = config.get("hardware") or {}
        max_batch = (int(hw.get("max_batch_5s", 2))
                     if durs and all(d >= 4.5 for d in durs)
                     else int(hw.get("max_batch_short", 5)))
        if len(shots) > max_batch:
            print(f"【批次保护】本次 {len(shots)} 镜（时长 {min(durs):.1f}~{max(durs):.1f}s），"
                  f"按规矩最多 {max_batch} 镜/批。先跑 2~5 镜给用户看；"
                  f"确需整片请加 --allow-big-batch。", file=sys.stderr, flush=True)
            return 2

    if args.no_guard:
        config["guard"]["enabled"] = False
    if args.no_face_guard:
        config["generation"]["face_guard"] = False

    logdir = Path(config["paths"]["logs"])
    logdir.mkdir(parents=True, exist_ok=True)
    logf = logdir / f"run_{project}_{datetime.now():%Y%m%d_%H%M%S}.log"

    style = sharpen_style(data.get("style", ""))
    for s in shots:
        s["_project"] = project
        shot_style = sharpen_style(s["style"]) if s.get("style") else style
        if shot_style:
            s["prompt"] = shot_style + ". " + s["prompt"]

    log(f"项目 {project}，共 {len(shots)} 个镜头", logf)
    min_free = float(config.get("guard", {}).get("min_free_gb", 20))
    out_root = Path(config["paths"]["output"])
    fg = free_gb(out_root)
    if fg < 0:
        log("警告：磁盘余量检测失败（输出路径不存在/权限不足），本次跳过磁盘保护", logf)
    else:
        log(f"磁盘保护：输出盘剩余 {fg:.1f}GB，低于 {min_free:.0f}GB 会停止整批", logf)
    if 0 <= fg < min_free:
        log(f"【磁盘保护】剩余 {fg:.1f}GB < {min_free:.0f}GB，已停止，避免写爆磁盘", logf)
        return 2
    prev_path = None

    if not args.dry_run:
        url = config["comfy_url"].rstrip("/")
        try:
            http_json(url + "/system_stats", timeout=5)
        except Exception:
            log("ComfyUI 没有在运行！请先双击 pipeline\\0_启动ComfyUI.bat，"
                "或在图形界面点“启动 ComfyUI”，再运行本脚本。", logf)
            return 2
        if gen.get("rdna3fa"):
            try:
                http_json(url + "/object_info/ApplyRDNA3FlashAttention", timeout=5)
            except Exception:
                log("警告：RDNA3 Flash Attention 节点未注册，已自动关闭该加速", logf)
                gen["rdna3fa"] = False
        if (gen.get("sla") or {}).get("enabled"):
            try:
                http_json(url + "/object_info/H3SLAAttentionROCM", timeout=5)
            except Exception:
                log("警告：SLA 节点未注册，已自动关闭 SLA 稀疏加速", logf)
                gen["sla"]["enabled"] = False
    _USED_REFS.clear()
    try:
        for shot in shots:
            sid = shot["id"]
            dst_dir = Path(config["paths"]["output"]) / project
            dst = dst_dir / f"shot_{sid}.mp4"
            if dst.exists() and not args.overwrite:
                log(f"跳过 {sid}（已存在 {dst}）", logf)
                prev_path = dst
                continue

            fg = free_gb(dst_dir)
            if fg < 0:
                log("警告：磁盘余量检测失败（镜头前），本次跳过磁盘保护", logf)
            if 0 <= fg < min_free:
                log(f"【磁盘保护】镜头 {sid} 前剩余 {fg:.1f}GB < {min_free:.0f}GB，停止整批", logf)
                return 2
            ref_names = ensure_refs(config, shot, logf, allow_missing=args.dry_run)
            prev_video = prev_path if (args.chain and prev_path and Path(prev_path).is_file()) else None
            nonce = datetime.now().strftime("%H%M%S_%f") if args.overwrite else ""
            prompt, seed, length = build_prompt(config, shot, ref_names,
                                                prev_video=prev_video,
                                                context_len=args.chain_context,
                                                logf=logf,
                                                nonce=nonce)
            if prev_video:
                log(f"  接力：从 {Path(prev_video).name} 取尾帧 {args.chain_context} 帧", logf)
            log(f"镜头 {sid}: seed={seed} frames={length} refs={','.join(ref_names)}", logf)
            if (gen.get("sla") or {}).get("enabled"):
                log(f"  SLA 稀疏注意力：sparsity={gen['sla'].get('sparsity_ratio', 0.85)} "
                    f"block={gen['sla'].get('block_size', '64')} dense_last={gen['sla'].get('dense_last_steps', 0)}", logf)
            if gen.get("rdna3fa"):
                log("  RDNA3 Flash Attention 已启用（gfx1100 Triton FA2）", logf)
            max_frames_warn = int((config.get("hardware") or {}).get("max_frames_warn", 180))
            if length > max_frames_warn:
                log(f"警告：{sid} 长度 {length} 帧（{length / float(config['generation']['fps']):.1f} 秒），"
                    f"超过当前档位告警阈值 {max_frames_warn} 帧，低显存档超时/OOM 风险高，建议单镜 ≤6 秒", logf)

            if args.dry_run:
                print(json.dumps(prompt, ensure_ascii=False, indent=2))
                continue

            jlog.emit("shot_start", shot=sid, seed=seed, frames=length,
                      refs=list(ref_names))
            rc = wait_cool(config, logf)
            if rc:
                if not args.keep_loaded:
                    free_comfy_memory(config["comfy_url"])
                    log("已请求 ComfyUI 释放模型/内存", logf)
                log("批处理因 GPU 过热超时停止，请人工降温后用 --start 续跑", logf)
                return 2
            last_err = None
            for attempt in range(1, 3):
                try:
                    t0 = time.time()
                    pid = submit(config, prompt, logf)
                    log(f"已排队 {pid}（第 {attempt} 次）", logf)
                    e = wait_done(config, pid, logf)
                    out = collect_output(config, shot, logf, nonce=nonce)
                    fg = free_gb(dst_dir)
                    if fg < 0:
                        log("警告：磁盘余量检测失败（重试后），本次跳过磁盘保护", logf)
                    if 0 <= fg < min_free:
                        log(f"【磁盘保护】镜头 {sid} 完成后剩余 {fg:.1f}GB < {min_free:.0f}GB，"
                            f"停止整批（已保留已完成镜头）", logf)
                        return 2
                    prev_path = out
                    try:
                        size_bytes = out.stat().st_size
                    except OSError:
                        size_bytes = 0
                    jlog.emit("shot_done", shot=sid, duration_sec=round(time.time() - t0, 3),
                              output=str(out), size_bytes=size_bytes,
                              wall_time=round(time.time() - t_batch, 3))
                    stats["done"] += 1
                    log(f"完成 {sid} -> {out}（{time.time()-t0:.0f}s）", logf)
                    last_err = None
                    break
                except Exception as ex:
                    last_err = ex
                    jlog.emit("shot_fail", shot=sid, attempt=attempt, error=str(ex),
                              wall_time=round(time.time() - t_batch, 3))
                    log(f"镜头 {sid} 第 {attempt} 次失败: {ex}", logf)
                    time.sleep(20)
            if last_err is not None:
                stats["failed"] += 1
                log(f"镜头 {sid} 最终失败，停止批处理。修好后可加 --start {sid} 继续", logf)
                if not args.keep_loaded:
                    free_comfy_memory(config["comfy_url"])
                    log("已请求 ComfyUI 释放模型/内存", logf)
                return 2

        if not args.dry_run and not args.keep_loaded:
            ok = free_comfy_memory(config["comfy_url"])
            log("已请求 ComfyUI 释放模型/内存" if ok else "释放内存请求失败（不影响已出镜头）", logf)
        log("批处理结束", logf)
        return 0
    finally:
        # 批次结束（含异常/提前 return）清理 input 下陈旧 novel_ref_*，避免无限堆积
        comfy_root = config.get("comfy_root")
        if comfy_root:
            cleanup_refs(Path(comfy_root) / "input", _USED_REFS, logf)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, KeyError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(2)
