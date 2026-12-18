# -*- coding: utf-8 -*-
# =============================================================================
# 小说转短剧流水线 · V2.0.0
# 作者：B站：弑神者十香  |  GitHub：canglongfei
# 版权：Copyright (c) 2026 弑神者十香（B站）/ canglongfei（GitHub）
# 许可：MIT（见 LICENSE）。请保留本品牌署名，勿去除品牌后转售。
# =============================================================================
"""
小说文本 -> shots.json （本地大模型，OpenAI 兼容 API）

自动探测本地大模型端点（LM Studio:1234 / Ollama:11434），
用 pipeline/llm_prompt_zh.example.txt（或用户自备 llm_prompt_zh.txt）作为提示词，把小说拆成分镜 JSON。
小说太长会按段落自动分块，多次调用后合并。

用法：
  python text_to_json.py --input 小说.txt [--out shots.json] [--model 模型名]

要点：
  - LM Studio：左侧 Developer 页启动 Server（默认 http://127.0.0.1:1234/v1）
  - Ollama：命令行 `set OLLAMA_ORIGINS=*` 后运行，或直接默认端口即可
    （端点 http://127.0.0.1:11434/v1）
"""
import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent

DEFAULT_ENDPOINTS = [
    "http://127.0.0.1:1234/v1",   # LM Studio
    "http://127.0.0.1:11434/v1",  # Ollama
]
PLACEHOLDER = "<<<在这里粘贴小说>>>"
MAX_CHARS_PER_CALL = 6000  # 每次喂给大模型的小说字符数上限
DEFAULT_MAX_TOKENS = 16384  # 单次输出上限（本地模型默认 8192 容易把长 JSON 截断）
MAX_TOKENS_CAP = 32768      # 翻倍重试的硬上限
CHARS_PER_SHOT = 50         # 镜头数量预算：约每 50 字文本折算 1 个镜头


def log(*a):
    print(*a, flush=True)


def load_config():
    p = HERE / "config.json"
    if p.is_file():
        try:
            return json.load(open(p, encoding="utf-8-sig"))
        except Exception as e:
            log("config.json 解析失败，使用默认配置:", e)
    return {}


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ---------------- LLM 接入 ----------------

def pick_endpoint(cfg) -> str:
    """返回第一个响应 /models 的本地端点。"""
    endpoints = list(cfg.get("llm", {}).get("endpoints") or DEFAULT_ENDPOINTS)
    for base in endpoints:
        try:
            r = requests.get(base.rstrip("/") + "/models", timeout=3)
            if r.status_code == 200:
                log("本地大模型端点:", base)
                return base.rstrip("/")
        except Exception:
            pass
        log("端点无响应:", base)
    raise SystemExit(
        "没有可用的本地大模型端点。请先：\n"
        "  LM Studio -> Developer -> Start Server (端口 1234)\n"
        "  或 Ollama -> ollama serve (端口 11434)\n"
        "也可以在 config.json 的 llm.endpoints 里自定义地址。"
    )


def pick_model(base: str, cfg, arg_model: str) -> str:
    m = arg_model or cfg.get("llm", {}).get("model", "")
    if m:
        log("使用模型:", m)
        return m
    try:
        ids = [d["id"] for d in requests.get(base + "/models", timeout=5).json().get("data", [])]
    except Exception:
        ids = []
    if not ids:
        raise SystemExit(f"{base}/models 没有返回模型列表，请用 --model 指定模型名。")
    # 优先挑中文/指令模型
    for kw in ("qwen", "glm", "deepseek", "chat"):
        for i in ids:
            if kw in i.lower():
                log("自动选择模型:", i, "（候选:", ", ".join(ids), "）")
                return i
    log("自动选择模型:", ids[0], "（候选:", ", ".join(ids), "）")
    return ids[0]


class Truncated(Exception):
    """模型输出被 max_tokens 截断（finish_reason=length）。"""

    def __init__(self, finish_reason, max_tokens):
        self.finish_reason = finish_reason
        self.max_tokens = max_tokens
        super().__init__(f"模型输出被截断（finish_reason={finish_reason}，max_tokens={max_tokens}）")


def chat(base, model, user_prompt, temperature, max_tokens=DEFAULT_MAX_TOKENS):
    r = requests.post(
        base.rstrip("/") + "/chat/completions",
        json={
            "model": model,
            "messages": [{"role": "user", "content": user_prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        },
        timeout=1800,
    )
    r.raise_for_status()
    j = r.json()
    choice = j["choices"][0]
    content = choice.get("message", {}).get("content") or ""
    # 被 max_tokens 截断：交给上层决定「翻倍重试 / 拆半」，不再当成普通解析失败白重试
    fr = choice.get("finish_reason")
    if fr in ("length", "max_tokens"):
        raise Truncated(fr, max_tokens)
    return content


def extract_json(text: str) -> dict:
    """容忍 ```json 围栏、前后废话，抠出最外层 JSON。"""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    a, b = text.find("{"), text.rfind("}")
    if a == -1 or b <= a:
        raise ValueError("返回内容里没有 JSON")
    return json.loads(text[a:b + 1])


def split_novel(text: str, max_chars: int):
    """按段落切块，避免超过本地模型上下文。"""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    if not paras:
        paras = [text.strip()]
    chunks, cur = [], ""
    for p in paras:
        # 单段超长则硬切
        while len(p) > max_chars:
            chunks.append(p[:max_chars])
            p = p[max_chars:]
        if len(cur) + len(p) + 2 > max_chars and cur:
            chunks.append(cur)
            cur = p
        else:
            cur = (cur + "\n\n" + p).strip()
    if cur:
        chunks.append(cur)
    return chunks


def calc_shot_budget(n_chars: int) -> int:
    """按文本长度折算镜头数预算：约每 50 字 1 镜，下限 3、上限 30。"""
    return max(3, min(30, math.ceil(n_chars / CHARS_PER_SHOT)))


def sanitize(data: dict, seed_start: int, max_shots: int = 0) -> dict:
    """兜底：补齐缺省字段、重排 id/seed。"""
    shots = data.get("shots") or []
    if not shots:
        raise ValueError("大模型没有产出任何镜头")
    out = []
    for i, s in enumerate(shots):
        out.append({
            "id": f"{i + 1:03d}",
            "duration": 5,
            "seed": seed_start + i,
            "prompt": str(s.get("prompt", "")).strip(),
            "dialogue": str(s.get("dialogue", "")).strip(),
            "narration": str(s.get("narration", "")).strip(),
            "emotion": str(s.get("emotion", "") or "平静").strip(),
            **({"voice": str(s["voice"]).strip()} if s.get("voice") else {}),
        })
    data["shots"] = out
    data.setdefault("project", "novel_proj")
    data.setdefault("character_ref", "hero.png")
    data.setdefault("style", "cinematic Chinese period drama, natural skin texture, soft light, 35mm film")
    if max_shots > 0 and len(data["shots"]) > max_shots:
        log(f"镜头数超预算 {len(data['shots'])}>{max_shots}，已截断保留前 {max_shots} 个"
            f"（如需保留全部请增大 --max-shots）")
        data["shots"] = data["shots"][:max_shots]
    return data


def split_half(text: str):
    """把一块按句末（其次断句标点、最后中点）拆成两半，两半都约等于原块一半。"""
    n = len(text)
    if n < 20:
        return None, None
    mid = n // 2
    lo, hi = max(1, int(n * 0.35)), min(n - 1, int(n * 0.65))
    cut = None
    for marks in ("。！？!?；;…\n", "，,、：:"):
        for i in range(lo, hi):
            if text[i] in marks:
                if cut is None or abs(i + 1 - mid) < abs(cut - mid):
                    cut = i + 1
        if cut is not None:
            break
    if cut is None:
        cut = mid
    left, right = text[:cut].strip(), text[cut:].strip()
    # 兜底：万一标点切出空片，直接硬切中点
    if not left or not right:
        cut = mid
        left, right = text[:cut].strip(), text[cut:].strip()
    if not left or not right:
        return None, None
    return left, right


def merge_data(a, b):
    a["shots"].extend(b["shots"])
    return a


def call_llm_chunk(chunk, template, base, model, temperature, retries=3,
                   max_tokens=DEFAULT_MAX_TOKENS, no_think=True, depth=0,
                   shot_budget=0):
    """单块转换。被截断时：先翻倍 max_tokens 重试一次，仍截断则拆半递归。"""
    pad = "  " * depth
    prompt = template.replace(PLACEHOLDER, chunk)
    if shot_budget > 0:
        prompt += (f"\n【镜头数量硬性要求】本段最多生成 {shot_budget} 个镜头；"
                   "每镜旁白不超过 22 字；把琐碎动作合并进相邻镜头，"
                   "宁少勿多，不要为每个细节单开镜头。")
    if no_think:
        prompt += "\n/no_think"   # Qwen3：关掉思考链，直接出 JSON

    def _ask(mt):
        """带 3 次重试的单次请求（截断错误不重试，直接抛给上层）。"""
        last = None
        for k in range(1, retries + 1):
            try:
                content = chat(base, model, prompt, temperature, max_tokens=mt)
                return sanitize(extract_json(content), seed_start=100,
                                max_shots=shot_budget)
            except Truncated:
                raise
            except Exception as e:
                last = e
                log(f"{pad}  调用失败（第 {k}/{retries} 次）: {e}")
                time.sleep(2)
        raise SystemExit(f"本地大模型调用失败: {last}")

    try:
        return _ask(max_tokens)
    except Truncated as e:
        log(f"{pad}  输出被截断：finish_reason={e.finish_reason}，"
            f"max_tokens={e.max_tokens}，块 {len(chunk)} 字")

    # 1) 翻倍 max_tokens 重试一次（上限 MAX_TOKENS_CAP）
    if max_tokens < MAX_TOKENS_CAP:
        nt = min(max_tokens * 2, MAX_TOKENS_CAP)
        log(f"{pad}  → max_tokens 翻倍到 {nt} 重试一次")
        try:
            return _ask(nt)
        except Truncated as e2:
            log(f"{pad}  翻倍后仍被截断：finish_reason={e2.finish_reason}，max_tokens={e2.max_tokens}")
        max_tokens = nt

    # 2) 拆半递归（每半约原块一半）
    left, right = split_half(chunk)
    if left is None:
        raise SystemExit(
            "本地大模型输出被截断且无法再拆块（finish_reason=length）："
            "这是输出上限，不是 3W 上下文不够；可调小 --max-chars（如 300）或调大 max_tokens。\n"
            f"  当前块 {len(chunk)} 字，max_tokens={max_tokens}"
        )
    log(f"{pad}  → 拆成两半递归：左 {len(left)} 字 / 右 {len(right)} 字")
    # 预算跟着文本走：左半拿一半（向上取整），右半拿剩余（至少 2）
    left_budget = math.ceil(shot_budget / 2) if shot_budget > 0 else 0
    right_budget = max(2, shot_budget - left_budget) if shot_budget > 0 else 0
    a = call_llm_chunk(left, template, base, model, temperature, retries=retries,
                       max_tokens=max_tokens, no_think=no_think, depth=depth + 1,
                       shot_budget=left_budget)
    b = call_llm_chunk(right, template, base, model, temperature, retries=retries,
                       max_tokens=max_tokens, no_think=no_think, depth=depth + 1,
                       shot_budget=right_budget)
    return merge_data(a, b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="小说 txt 路径")
    ap.add_argument("--out", default="", help="输出 shots.json 路径，默认与小说同目录")
    ap.add_argument("--model", default="", help="模型名，留空自动选择")
    ap.add_argument("--max-chars", type=int, default=0,
                    help="每次调用允许的小说字数（越小输出越短、越不容易被截断）")
    ap.add_argument("--max-tokens", type=int, default=0,
                    help="单次输出上限，默认取 config.llm.max_tokens（16384）；被截断会自动翻倍重试并拆半")
    ap.add_argument("--max-shots", type=int, default=0,
                    help="每块镜头数量预算（0=自动：约每 50 字 1 镜，3~30；指定后整篇统一用该值）")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.is_absolute():
        src = (HERE / src).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到小说文件: {src}")

    novel = read_text(src).strip()
    if not novel:
        raise SystemExit("小说内容为空")

    prompt_file = HERE / "llm_prompt_zh.txt"
    if not prompt_file.is_file():
        prompt_file = HERE / "llm_prompt_zh.example.txt"
    template = prompt_file.read_text(encoding="utf-8-sig")
    if PLACEHOLDER not in template:
        raise SystemExit(f"{prompt_file.name} 里缺少占位符 <<<在这里粘贴小说>>>")

    cfg = load_config()
    t0 = time.time()
    base = pick_endpoint(cfg)
    model = pick_model(base, cfg, args.model)
    temperature = float(cfg.get("llm", {}).get("temperature", 0.4))
    max_chars = args.max_chars or int(cfg.get("llm", {}).get("max_chars_per_call", MAX_CHARS_PER_CALL))
    # --max-tokens 优先，其次 config.llm.max_tokens，最后默认 16384
    max_tokens = (args.max_tokens
                  or int(cfg.get("llm", {}).get("max_tokens", 0))
                  or DEFAULT_MAX_TOKENS)

    chunks = split_novel(novel, max_chars)
    log(f"小说 {len(novel)} 字，切成 {len(chunks)} 块，逐块转换...")
    log(f"镜头预算: 每镜≈{CHARS_PER_SHOT} 字" + ("（--max-shots 指定）" if args.max_shots else "（自动）"))

    merged = None
    for i, chunk in enumerate(chunks, 1):
        log(f"PROGRESS {i} {len(chunks)}")
        budget = args.max_shots or calc_shot_budget(len(chunk))
        log(f"---- 第 {i}/{len(chunks)} 块（{len(chunk)} 字, max_tokens={max_tokens}, 镜头预算={budget}）----")
        data = call_llm_chunk(chunk, template, base, model, temperature, no_think=True,
                              max_tokens=max_tokens, shot_budget=budget)
        if merged is None:
            merged = data
        else:
            merged["shots"].extend(data["shots"])
        log(f"  累计镜头数: {len(merged['shots'])}")

    # 重排 id / seed，保证全篇连续
    merged = sanitize(merged, seed_start=100)

    out = Path(args.out) if args.out else src.parent / "shots.json"
    if not out.is_absolute():
        out = (HERE / out).resolve()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    n_dialog = sum(1 for s in merged["shots"] if s["dialogue"])
    log(f"完成！共 {len(merged['shots'])} 个镜头（{n_dialog} 个有台词），耗时 {time.time() - t0:.0f}s")
    log(f"镜头预算合计: 每镜≈{CHARS_PER_SHOT} 字")
    log("已保存:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
