#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""config_check.py — Novel2Drama config.json 离线校验。

纯标准库实现，**不导入 torch / ComfyUI**，可被其他脚本 import。

用法：
    python config_check.py [--config config.json] [--json]

输出 ✅/❌ + 中文修复建议；退出码：
    0  未发现 ERROR（可能存在 WARN）
    1  发现 ERROR，或配置文件缺失 / JSON 非法
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 - 非交互环境可能不支持
    pass

ERROR = "ERROR"
WARN = "WARN"

HARDWARE_PROFILES = ("rdna3_high", "rdna3_mid", "rdna3_low", "nvidia_infra")
TTS_ENGINES = ("auto", "xfyun", "edge")

# 必需键（点号路径）；llm.endpoints 要求至少一项
REQUIRED_FIELDS = (
    ("comfy_root",),
    ("comfy_url",),
    ("paths", "output"),
    ("models", "diffusion"),
    ("models", "clip"),
    ("models", "video_vae"),
    ("models", "audio_vae"),
    ("models", "lora"),
    ("generation", "fps"),
    ("generation", "width"),
    ("generation", "height"),
    ("generation", "steps"),
    ("llm", "endpoints"),
)

# 必需键中取值应为数字（而非字符串）的字段
NUMERIC_FIELDS = ("generation.fps", "generation.width", "generation.height", "generation.steps")
LIST_FIELDS = ("llm.endpoints",)


def _issue(level: str, field: str, message: str) -> dict:
    return {"level": level, "field": field, "message": message}


def _lookup(cfg, parts):
    """按路径取值，返回 (value, found)。"""
    cur = cfg
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def _is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _output_dir_problem(value: str):
    """检查输出目录是否可创建/可写（不实际创建目录，避免副作用）。"""
    out_dir = Path(value)
    try:
        if out_dir.is_dir():
            if not os.access(out_dir, os.W_OK):
                return f"输出目录不可写：{out_dir}"
            return ""
        # 目录尚不存在：向上找最近的已存在祖先，判断能否在其下创建
        probe = out_dir
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if not probe.is_dir():
            return f"输出目录路径无效：{out_dir}"
        if not os.access(probe, os.W_OK):
            return f"输出目录所在位置不可写，无法创建：{out_dir}"
        return ""
    except OSError as exc:  # noqa: BLE001 - 需要把错误展示给用户
        return f"输出目录不可用：{out_dir}（{exc}）"


def validate_config(cfg: dict) -> list:
    """校验配置字典，返回 [{level, field, message}, ...]。"""
    issues: list = []
    if not isinstance(cfg, dict):
        return [_issue(ERROR, "config", "配置根节点必须是 JSON 对象（dict）")]

    # 1) 必需键
    for parts in REQUIRED_FIELDS:
        field = ".".join(parts)
        value, found = _lookup(cfg, parts)
        if not found or _is_empty(value):
            if parts[-1] == "endpoints":
                hint = "请至少配置一个 LLM 端点，例如 http://127.0.0.1:1234/v1"
            else:
                hint = f"请在 config.json 中补全「{field}」"
            issues.append(_issue(ERROR, field, f"缺少必需配置项「{field}」。建议：{hint}"))
            continue
        if field not in NUMERIC_FIELDS and field not in LIST_FIELDS and not isinstance(value, str):
            issues.append(
                _issue(ERROR, field, f"「{field}」应为字符串，当前类型为 {type(value).__name__}")
            )

    # 2) llm.endpoints 必须是列表
    endpoints, found = _lookup(cfg, ("llm", "endpoints"))
    if found and not _is_empty(endpoints) and not isinstance(endpoints, list):
        issues.append(
            _issue(ERROR, "llm.endpoints", "llm.endpoints 必须是数组（列表），当前类型为 "
                     f"{type(endpoints).__name__}")
        )

    # 3) generation 取值范围
    generation = cfg.get("generation")
    generation = generation if isinstance(generation, dict) else {}
    numeric_rules = (
        ("fps", "number"),
        ("width", "int"),
        ("height", "int"),
        ("steps", "number"),
    )
    for name, kind in numeric_rules:
        if name not in generation:
            continue
        value = generation[name]
        if kind == "int":
            ok = isinstance(value, int) and not isinstance(value, bool) and value > 0
            detail = "必须是正整数"
        else:
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
            detail = "必须是大于 0 的数字"
        if not ok:
            issues.append(
                _issue(ERROR, f"generation.{name}",
                       f"generation.{name} 非法：{value!r}，{detail}")
            )

    # 4) paths 字符串
    paths = cfg.get("paths")
    paths = paths if isinstance(paths, dict) else {}
    for name in ("output", "refs", "logs"):
        if name not in paths:
            continue
        value = paths[name]
        if not isinstance(value, str) or not value.strip():
            issues.append(
                _issue(ERROR, f"paths.{name}",
                       f"paths.{name} 必须是非空字符串，当前为 {value!r}")
            )

    # 5) 路径可写性（WARN）
    comfy_root = cfg.get("comfy_root")
    if isinstance(comfy_root, str) and comfy_root.strip() and not Path(comfy_root).is_dir():
        issues.append(
            _issue(WARN, "comfy_root",
                   f"目录不存在：{comfy_root}（请按本机 ComfyUI 安装目录修改）")
        )

    out_value = paths.get("output")
    if isinstance(out_value, str) and out_value.strip():
        problem = _output_dir_problem(out_value)
        if problem:
            issues.append(_issue(WARN, "paths.output", problem))

    # 6) 枚举校验（存在时才检查）
    hardware = cfg.get("hardware")
    if isinstance(hardware, dict) and "profile" in hardware:
        profile = hardware["profile"]
        if not isinstance(profile, str) or profile not in HARDWARE_PROFILES:
            issues.append(
                _issue(ERROR, "hardware.profile",
                       f"硬件档位非法：{profile!r}，必须是 {'/'.join(HARDWARE_PROFILES)} 之一")
            )

    tts = cfg.get("tts")
    if isinstance(tts, dict) and "engine" in tts:
        engine = tts["engine"]
        if not isinstance(engine, str) or engine not in TTS_ENGINES:
            issues.append(
                _issue(ERROR, "tts.engine",
                       f"配音引擎非法：{engine!r}，必须是 {'/'.join(TTS_ENGINES)} 之一")
            )

    return issues


def format_issues(issues: list) -> str:
    """把校验结果格式化为可读文本。"""
    lines = []
    for item in issues:
        mark = "❌" if item["level"] == ERROR else "⚠️"
        lines.append(f"{mark} [{item['level']}] {item['field']}: {item['message']}")
    errors = [i for i in issues if i["level"] == ERROR]
    warns = [i for i in issues if i["level"] == WARN]
    lines.append("")
    lines.append(
        f"{'❌' if errors else '✅'} 校验结果：ERROR {len(errors)} / WARN {len(warns)}"
    )
    return "\n".join(lines)


def load_config(path) -> tuple:
    """读取配置文件，返回 (cfg, error_message)。"""
    p = Path(path)
    if not p.is_absolute():
        p = Path(__file__).resolve().parent / p
    try:
        text = p.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None, f"找不到配置文件：{p}"
    except OSError as exc:
        return None, f"读取配置文件失败：{p}（{exc}）"
    try:
        cfg = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"配置文件不是合法 JSON：{p}（{exc}）"
    if not isinstance(cfg, dict):
        return None, f"配置文件根节点必须是 JSON 对象：{p}"
    return cfg, None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Novel2Drama config.json 离线校验")
    parser.add_argument("--config", default="config.json", help="配置文件路径（默认 config.json）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出校验结果")
    args = parser.parse_args(argv)

    cfg, err = load_config(args.config)
    if err is not None:
        if args.json:
            print(json.dumps([_issue(ERROR, "config", err)], ensure_ascii=False, indent=2))
        else:
            print(f"❌ [ERROR] config: {err}")
        return 1

    issues = validate_config(cfg)
    if args.json:
        print(json.dumps(issues, ensure_ascii=False, indent=2))
    else:
        print(format_issues(issues))
    return 1 if any(i["level"] == ERROR for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
