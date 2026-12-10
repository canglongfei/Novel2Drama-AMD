# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""
小说文本 -> shots.json （本地大模型，OpenAI 兼容 API）

自动探测本地大模型端点（LM Studio:1234 / Ollama:11434），
用 pipeline/llm_prompt_zh.txt 作为提示词，把小说拆成分镜 JSON。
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


def chat(base, model, user_prompt, temperature, max_tokens=8192):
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
    # 被 max_tokens 截断时给出的明确提示，避免“解析失败→默默重试”浪费时间
    if choice.get("finish_reason") == "length":
        raise ValueError("模型输出被 max_tokens 截断（finish_reason=length）："
                         "请调小 --max-chars 或调大 max_tokens")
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


def sanitize(data: dict, seed_start: int) -> dict:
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
    return data


def call_llm_chunk(chunk, template, base, model, temperature, retries=3, max_tokens=8192, no_think=True):
    prompt = template.replace(PLACEHOLDER, chunk)
    if no_think:
        prompt += "\n/no_think"   # Qwen3：关掉思考链，直接出 JSON
    last = None
    for k in range(1, retries + 1):
        try:
            content = chat(base, model, prompt, temperature, max_tokens=max_tokens)
            data = extract_json(content)
            return sanitize(data, seed_start=100)
        except Exception as e:
            last = e
            log(f"  调用失败（第 {k}/{retries} 次）: {e}")
            time.sleep(2)
    raise SystemExit(f"本地大模型调用失败: {last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="小说 txt 路径")
    ap.add_argument("--out", default="", help="输出 shots.json 路径，默认与小说同目录")
    ap.add_argument("--model", default="", help="模型名，留空自动选择")
    ap.add_argument("--max-chars", type=int, default=0,
                    help="每次调用允许的小说字数（越小输出越短、越不容易被截断）")
    ap.add_argument("--max-tokens", type=int, default=0, help="单次输出上限，默认 8192")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.is_absolute():
        src = (HERE / src).resolve()
    if not src.is_file():
        raise SystemExit(f"找不到小说文件: {src}")

    novel = read_text(src).strip()
    if not novel:
        raise SystemExit("小说内容为空")

    template = (HERE / "llm_prompt_zh.txt").read_text(encoding="utf-8-sig")
    if PLACEHOLDER not in template:
        raise SystemExit("llm_prompt_zh.txt 里缺少占位符 <<<在这里粘贴小说>>>")

    cfg = load_config()
    t0 = time.time()
    base = pick_endpoint(cfg)
    model = pick_model(base, cfg, args.model)
    temperature = float(cfg.get("llm", {}).get("temperature", 0.4))
    max_chars = args.max_chars or int(cfg.get("llm", {}).get("max_chars_per_call", MAX_CHARS_PER_CALL))

    chunks = split_novel(novel, max_chars)
    log(f"小说 {len(novel)} 字，切成 {len(chunks)} 块，逐块转换...")

    merged = None
    for i, chunk in enumerate(chunks, 1):
        log(f"---- 第 {i}/{len(chunks)} 块（{len(chunk)} 字）----")
        data = call_llm_chunk(chunk, template, base, model, temperature, no_think=True,
                              max_tokens=(args.max_tokens or 8192))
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
    log("已保存:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
