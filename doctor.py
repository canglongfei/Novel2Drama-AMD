#!/usr/bin/env python3
"""doctor.py — 本地环境一键自检（Windows / ComfyUI 便携版优先）。

只读检查，不启动 ComfyUI、不调用 GPU、不联网（端口探测仅本机回环）。
输出 PASS / WARN / FAIL 行；有 FAIL 时退出码 1。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN_FREE_GB = 20.0


def _check(name: str, status: str, detail: str) -> dict:
    return {"name": name, "status": status, "detail": detail}


def check_python() -> dict:
    ok = sys.version_info >= (3, 10)
    return _check("python", "PASS" if ok else "FAIL",
                  f"{sys.version.split()[0]}（需要 3.10+）")


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except Exception as exc:  # noqa: BLE001 - 需要把错误展示给用户
        return exc


def check_config(path: Path) -> list[dict]:
    out = []
    data = _load_json(path)
    if isinstance(data, Exception):
        out.append(_check("config.json", "FAIL", f"JSON 解析失败：{data}"))
        return out
    if data is None:
        out.append(_check("config.json", "FAIL", f"找不到：{path}"))
        return out
    out.append(_check("config.json", "PASS", str(path)))

    text = path.read_text(encoding="utf-8-sig")
    if "YOUR_" in text:
        out.append(_check("credentials", "WARN",
                          "config.json 仍是 YOUR_* 占位符，请按需填写（TTS/LM 等）"))
    else:
        out.append(_check("credentials", "PASS", "未发现占位符"))

    root = str(data.get("comfy_root", "") or "").strip()
    if not root:
        out.append(_check("comfy_root", "WARN", "未配置 comfy_root"))
    elif Path(root).is_dir():
        out.append(_check("comfy_root", "PASS", root))
    else:
        out.append(_check("comfy_root", "FAIL", f"目录不存在：{root}"))
    return out


def check_port(host: str = "127.0.0.1", port: int = 8188, timeout: float = 0.4) -> dict:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return _check("comfyui_port", "PASS", f"{host}:{port} 可连接")
    except OSError:
        return _check("comfyui_port", "WARN",
                      f"{host}:{port} 未监听（手动启动 ComfyUI 后可用）")


def check_tools() -> list[dict]:
    out = []
    ff = shutil.which("ffmpeg")
    if ff:
        out.append(_check("ffmpeg", "PASS", ff))
    else:
        try:
            import imageio_ffmpeg  # type: ignore
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            out.append(_check("ffmpeg", "PASS", f"imageio-ffmpeg: {exe}"))
        except Exception:  # noqa: BLE001
            out.append(_check("ffmpeg", "WARN",
                              "未找到 ffmpeg / imageio-ffmpeg（拼接+字幕会失败）"))
    try:
        import importlib.util
        has = importlib.util.find_spec("edge_tts") is not None
    except Exception:  # noqa: BLE001
        has = False
    out.append(_check("edge-tts", "PASS" if has else "WARN",
                      "已安装" if has else "未安装（可选，免费 TTS 需要）"))
    return out


def check_disk(path: Path) -> dict:
    try:
        usage = shutil.disk_usage(path)
        free = usage.free / (1024 ** 3)
        status = "PASS" if free >= MIN_FREE_GB else "WARN"
        return _check("disk_free", status, f"{path} 剩余 {free:.1f} GB")
    except Exception as exc:  # noqa: BLE001
        return _check("disk_free", "WARN", f"无法读取磁盘：{exc}")


def check_profiles() -> dict:
    pdir = HERE / "profiles"
    if not pdir.is_dir():
        return _check("profiles", "WARN", "profiles/ 不存在")
    bad = []
    names = []
    for f in sorted(pdir.glob("*.json")):
        try:
            json.loads(f.read_text(encoding="utf-8-sig"))
            names.append(f.stem)
        except Exception:  # noqa: BLE001
            bad.append(f.name)
    if bad:
        return _check("profiles", "FAIL", "无法解析：" + ", ".join(bad))
    return _check("profiles", "PASS", "、".join(names) or "无档位文件")


def check_shots_example() -> dict:
    p = HERE / "shots.example.json"
    data = _load_json(p)
    if isinstance(data, Exception) or data is None:
        return _check("shots.example.json", "WARN", "缺失或无法解析")
    return _check("shots.example.json", "PASS", f"{len(data.get('shots', []))} 个镜头")


def collect_checks(config_path: Path, probe_port: bool = True) -> list[dict]:
    checks = [check_python()]
    checks.extend(check_config(config_path))
    checks.extend(check_tools())
    checks.append(check_profiles())
    checks.append(check_shots_example())
    checks.append(check_disk(HERE))
    if probe_port:
        checks.append(check_port())
    return checks


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Novel2Drama 本地环境自检")
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--strict", action="store_true", help="WARN 也视为失败")
    ap.add_argument("--no-port-probe", action="store_true", help="跳过 8188 端口探测")
    args = ap.parse_args(argv)

    checks = collect_checks(Path(args.config), probe_port=not args.no_port_probe)
    if args.json:
        print(json.dumps(checks, ensure_ascii=False, indent=2))
    else:
        for c in checks:
            print(f"[{c['status']:4}] {c['name']}: {c['detail']}")

    bad = [c for c in checks if c["status"] == "FAIL"]
    warns = [c for c in checks if c["status"] == "WARN"]
    if not args.json:
        print(f"\n结果：PASS {len(checks)-len(bad)-len(warns)} / WARN {len(warns)} / FAIL {len(bad)}")
    if bad or (args.strict and warns):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
