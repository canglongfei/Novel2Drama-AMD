#!/usr/bin/env python3
"""config_check.py — config.json 结构/类型/枚举/路径体检（离线，不依赖 ComfyUI）。

用法：
    python config_check.py [--config config.json] [--json]
有 ERROR 时退出码 1；仅 WARN 时退出码 0。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILES = {"rdna3_high", "rdna3_mid", "rdna3_low", "nvidia_infra"}
ENGINES = {"auto", "xfyun", "edge"}

REQUIRED = [
    "comfy_root", "comfy_url", "paths.output",
    "models.diffusion", "models.clip", "models.video_vae",
    "models.audio_vae", "models.lora",
    "generation.fps", "generation.width", "generation.height", "generation.steps",
]


def _get(cfg, dotted):
    cur = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def validate_config(cfg: dict) -> list[dict]:
    out: list[dict] = []

    def add(level, field, message):
        out.append({"level": level, "field": field, "message": message})

    for field in REQUIRED:
        if _get(cfg, field) in (None, ""):
            add("ERROR", field, "缺失或为空")
    if not isinstance(cfg, dict):
        return [{"level": "ERROR", "field": "<root>", "message": "config 必须是 JSON 对象"}]

    fps = _get(cfg, "generation.fps")
    if fps is not None and (not isinstance(fps, (int, float)) or fps <= 0):
        add("ERROR", "generation.fps", "必须是 >0 的数字")
    for k in ("width", "height", "steps"):
        v = _get(cfg, f"generation.{k}")
        if v is not None and (not isinstance(v, int) or v <= 0):
            add("ERROR", f"generation.{k}", "必须是正整数")

    profile = _get(cfg, "hardware.profile")
    if profile is not None and profile not in PROFILES:
        add("ERROR", "hardware.profile", f"不在四档内：{sorted(PROFILES)}")
    engine = _get(cfg, "tts.engine")
    if engine is not None and engine not in ENGINES:
        add("ERROR", "tts.engine", f"必须是 {sorted(ENGINES)} 之一")

    root = _get(cfg, "comfy_root")
    if isinstance(root, str) and root and not Path(root).is_dir():
        add("WARN", "comfy_root", f"目录不存在：{root}")
    outdir = _get(cfg, "paths.output")
    if isinstance(outdir, str) and outdir and not Path(outdir).exists():
        add("WARN", "paths.output", f"输出目录尚不存在（首次运行会创建）：{outdir}")

    endpoints = _get(cfg, "llm.endpoints")
    if not endpoints:
        add("ERROR", "llm.endpoints", "至少配置一个本地 LLM 端点（LM Studio/Ollama）")
    return out


def load_config(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise SystemExit(f"找不到配置文件：{path}")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"配置文件不是合法 JSON：{path}（{exc}）")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Novel2Drama config.json 体检")
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config))
    checks = validate_config(cfg)
    if args.json:
        print(json.dumps(checks, ensure_ascii=False, indent=2))
    else:
        if not checks:
            print("✅ config.json 结构/类型/枚举检查通过")
        for c in checks:
            icon = "❌" if c["level"] == "ERROR" else "⚠️"
            print(f"{icon} {c['level']} {c['field']}: {c['message']}")
        errs = sum(1 for c in checks if c["level"] == "ERROR")
        warns = sum(1 for c in checks if c["level"] == "WARN")
        print(f"\n结果：ERROR {errs} / WARN {warns}")
    return 1 if any(c["level"] == "ERROR" for c in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
