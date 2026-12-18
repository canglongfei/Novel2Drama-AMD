# -*- coding: utf-8 -*-
"""hw_profile.py — 硬件分档配置（D3 基础 + D4 自动分档增强）。

档位文件在 profiles/<name>.json；config.json -> hardware.profile 指默认档位；
run_batch.py --profile <name> 可临时覆盖；命令行其它参数（--width/--steps/--rdna3fa …）优先级最高。

D4 增强：
  * 新增 detect_rocm_version()：hipconfig / rocminfo / HIP_PATH / ROCM_PATH /
    C:\\Program Files\\AMD\\ROCm\\* 多级探测，全部失败返回空串，绝不抛异常；
    非 Windows 不触发 Windows 专属目录推断。
  * detect_profile() 返回值由 tuple 扩展为 dict：
    gpu_names / vram_gb / rocm_version / backend / profile / reason。
  * --detect 增加 --json 开关，输出机器可读 JSON。
  * 保守原则：型号与显存都识别不到时 profile 为空，不瞎猜；NVIDIA 一律走 nvidia_infra。

用法：
  python hw_profile.py --list                 # 列出档位
  python hw_profile.py --show rdna3_mid       # 打印档位 JSON
  python hw_profile.py --detect               # 人性化文本：GPU/VRAM/ROCm/建议档位/理由
  python hw_profile.py --detect --json        # 机器可读 JSON
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILE_DIR = HERE / "profiles"
NAME_RE = re.compile(r"^[a-z0-9_]+$")

# 从命令输出里提取 ROCm 版本号；支持 "6.2.x"、"6.2.4"、"ROCm Version:"/"rocm_version:" 等写法。
_ROCM_VER_RE = re.compile(
    r"ROCm[\s_]*(?:version|VERSION)?[\s:=]*([0-9]+(?:\.[0-9]+)*(?:\.x)?)",
    re.IGNORECASE,
)
# 纯数字版本行（如 version.txt 里只写 "6.2.4"）。
_BARE_VER_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)*(?:\.x)?)\s*$", re.MULTILINE)
# 目录名形如 6.2.4 / 6.3.0 的判定。
_DIR_VER_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)*(?:\.x)?)$")


def list_profiles():
    return sorted(p.stem for p in PROFILE_DIR.glob("*.json"))


def load_profile(name):
    if not NAME_RE.match(str(name)):
        raise ValueError("非法档位名：{0!r}".format(name))
    path = PROFILE_DIR / (name + ".json")
    if not path.is_file():
        raise FileNotFoundError("档位不存在：{0}（可用：{1}）".format(name, ", ".join(list_profiles())))
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("name") != name:
        raise ValueError("档位文件 name 字段不匹配：{0}.json -> {1!r}".format(name, data.get("name")))
    return data


def apply_profile(config, name):
    """把档位合并进 config（原地修改），返回档位 dict。

    合并顺序：config 默认 < profile；CLI 覆盖应在调用本函数之后做。
    """
    prof = load_profile(name)
    gen = config.setdefault("generation", {})
    for key, value in (prof.get("generation") or {}).items():
        if isinstance(value, dict):
            current = gen.get(key)
            if isinstance(current, dict):
                current.update(value)
            else:
                gen[key] = dict(value)
        else:
            gen[key] = value
    hardware = config.setdefault("hardware", {})
    hardware["profile"] = name
    hardware.update(prof.get("batch") or {})
    hardware.update(prof.get("hardware") or {})
    return prof


def detect_backend():
    """保守检测（只查命令/环境变量，不导入 torch，不跑 GPU）。"""
    if shutil.which("nvidia-smi"):
        return "cuda"
    if shutil.which("rocm-smi"):
        return "rocm"
    if os.environ.get("HIP_VISIBLE_DEVICES") is not None:
        return "rocm"
    return "unknown"


def detect_gpu_names():
    """用 WMI 读取显卡型号（Windows；失败返回空列表，不抛异常）。"""
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_VideoController).Name",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    except Exception:
        pass
    return []


def detect_vram_gb():
    """Windows 注册表读取显卡显存（QWORD，能正确表示 >4GB；失败返回 0）。"""
    try:
        import winreg
    except ImportError:
        return 0
    key_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path)
    except OSError:
        return 0
    best = 0
    try:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    size, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
                    best = max(best, int(size))
            except (OSError, ValueError):
                continue
    finally:
        root.Close()
    return int(round(best / (1024 ** 3))) if best else 0


# ---------------------------------------------------------------------------
# D4：ROCm 版本探测
# ---------------------------------------------------------------------------

def _is_windows():
    """是否 Windows（单独抽出来，便于测试替换、避免直接依赖 os.name）。"""
    return os.name == "nt"


def _rocm_dir_candidates():
    """ROCm 安装目录候选；非 Windows 返回空列表（不触发 Windows 专属推断）。"""
    if not _is_windows():
        return []
    base = Path(r"C:\Program Files\AMD\ROCm")
    return [base] if base.is_dir() else []


def _probe_command(cmd, timeout=20):
    """安全执行命令并返回 stdout 文本；任何异常/非零退出码都返回空串。"""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
    except Exception:
        return ""
    if getattr(proc, "returncode", 0) != 0:
        return ""
    return getattr(proc, "stdout", "") or ""


def parse_rocm_version_text(text):
    """从命令/文件文本中解析 ROCm 版本号；解析不到返回空串。"""
    if not text:
        return ""
    match = _ROCM_VER_RE.search(text)
    if match:
        return match.group(1)
    # 兼容只写数字的版本文件（如 "6.2.4"）。
    bare = _BARE_VER_RE.search(text)
    if bare:
        return bare.group(1)
    return ""


def _parse_dir_version(base):
    """从安装目录推断版本：优先 version.txt / rocm_version.txt，其次版本号子目录。"""
    try:
        base = Path(base)
    except Exception:
        return ""
    try:
        if not base.is_dir():
            return ""
    except OSError:
        return ""
    # 1) 常见版本文件。
    for name in ("version.txt", "rocm_version.txt", "ROCm_version.txt"):
        try:
            candidate = base / name
            if candidate.is_file():
                version = parse_rocm_version_text(
                    candidate.read_text(encoding="utf-8", errors="replace")
                )
                if version:
                    return version
        except OSError:
            continue
    # 2) 版本号子目录，如 C:\\Program Files\\AMD\\ROCm\\6.2.4。
    try:
        for child in sorted(base.iterdir()):
            if not child.is_dir():
                continue
            match = _DIR_VER_RE.match(child.name)
            if match:
                return match.group(1)
    except OSError:
        return ""
    return ""


def detect_rocm_version(timeout=20):
    """探测本机 ROCm 版本，失败一律返回空串，绝不抛异常。

    探测顺序：
      1. `hipconfig --version`（超时 20s）
      2. `rocminfo`（超时 20s）
      3. 环境变量 HIP_PATH / ROCM_PATH 指向的安装目录
      4. `C:\\Program Files\\AMD\\ROCm\\*`（仅 Windows）
    非 Windows 平台跳过第 4 步；全部失败返回 ""。
    """
    try:
        version = parse_rocm_version_text(_probe_command(["hipconfig", "--version"], timeout))
        if version:
            return version

        version = parse_rocm_version_text(_probe_command(["rocminfo"], timeout))
        if version:
            return version

        for env_name in ("HIP_PATH", "ROCM_PATH"):
            base = os.environ.get(env_name)
            if base:
                version = _parse_dir_version(base)
                if version:
                    return version

        for base in _rocm_dir_candidates():
            version = _parse_dir_version(base)
            if version:
                return version
    except Exception:
        # 探测失败绝不让上层崩溃。
        pass
    return ""


# ---------------------------------------------------------------------------
# D4：型号 + 显存 → 档位
# ---------------------------------------------------------------------------

def classify_profile(gpu_names, vram_gb):
    """纯函数：显卡型号列表 + 显存(GB) → (档位, 理由)。

    保守原则：型号与显存都识别不到时档位为空串，不做无依据猜测。
    """
    names = list(gpu_names or [])
    joined = " ".join(names).upper()
    vram = int(vram_gb or 0)

    if "NVIDIA" in joined:
        return "nvidia_infra", "识别到 NVIDIA 显卡，走基础设施档 nvidia_infra（不做 AMD 加速）"
    if re.search(r"7900\s*XTX", joined) or vram >= 24:
        return "rdna3_high", "识别到 7900 XTX 或显存 ≥24G，建议 rdna3_high"
    if re.search(r"7900\s*XT", joined) or vram >= 20:
        return "rdna3_mid", "识别到 7900 XT 或显存 ≥20G，建议 rdna3_mid"
    if re.search(r"(7800|7700|7600)", joined) or vram >= 12:
        return "rdna3_low", "识别到 7800/7700/7600 或显存 ≥12G，建议 rdna3_low"
    if not names and vram <= 0:
        return "", "未识别到 GPU 型号与显存，保守返回空档位（不猜测）"
    return "", "型号/显存信息不足以判定，保守返回空档位（不猜测）"


def detect_profile():
    """自动分档，返回 dict：

    {
        gpu_names:   list[str],   # 检测到的显卡型号（可能为空）
        vram_gb:     int,         # 显存 GB（识别不到为 0）
        rocm_version: str,        # ROCm 版本（识别不到为 ""）
        backend:     str,         # cuda / rocm / unknown
        profile:     str,         # 建议档位（保守，识别不到为 ""）
        reason:      str,         # 命中规则说明
    }
    """
    names = detect_gpu_names()
    vram_gb = detect_vram_gb()
    rocm_version = detect_rocm_version()
    backend = detect_backend()

    joined = " ".join(names).upper()
    if "NVIDIA" in joined:
        backend = "cuda"

    profile, reason = classify_profile(names, vram_gb)
    if profile.startswith("rdna3_") and backend == "unknown":
        backend = "rocm"
    if rocm_version:
        reason = reason + "；ROCm {0}".format(rocm_version)

    return {
        "gpu_names": names,
        "vram_gb": vram_gb,
        "rocm_version": rocm_version,
        "backend": backend,
        "profile": profile,
        "reason": reason,
    }


def suggest_profile(backend):
    """仅按后端给出兜底建议（保留 D3 兼容）。"""
    return {"rocm": "rdna3_mid", "cuda": "nvidia_infra"}.get(backend, "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="硬件档位工具（D3+D4，自动分档增强）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="列出档位")
    group.add_argument("--show", metavar="NAME", help="打印档位 JSON")
    group.add_argument("--detect", action="store_true", help="检测硬件并给出建议档位")
    ap.add_argument("--json", action="store_true", help="与 --detect 搭配，输出机器可读 JSON")
    args = ap.parse_args(argv)

    if args.list or not any([args.show, args.detect]):
        for name in list_profiles():
            prof = load_profile(name)
            print("{0:<14} {1}".format(name, prof.get("description", "")))
        return 0
    if args.show:
        print(json.dumps(load_profile(args.show), ensure_ascii=False, indent=2))
        return 0

    info = detect_profile()
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if info.get("gpu_names"):
        print("GPU: " + "; ".join(info["gpu_names"]))
    else:
        print("GPU: （未识别到）")
    if info.get("vram_gb"):
        print("VRAM: {0} GB".format(info["vram_gb"]))
    else:
        print("VRAM: （未识别到）")
    print("ROCm: {0}".format(info.get("rocm_version") or "（未识别到）"))
    print("backend: {0}".format(info.get("backend") or "unknown"))
    print("建议档位: {0}".format(info.get("profile") or "（无法判断，请手动选）"))
    print("理由: {0}".format(info.get("reason") or "（无）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
