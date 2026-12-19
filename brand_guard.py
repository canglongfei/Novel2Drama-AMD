# -*- coding: utf-8 -*-
"""brand_guard.py — 品牌署名与文件完整性自检（V2.0.1）

只读检查，不做任何删除、加密、改写或联网行为。

用法：
  python brand_guard.py --check            # 自检；缺失/哈希不符只警告，退出 0
  python brand_guard.py --check --strict   # 缺失/哈希不符时退出 1

检查内容：
  1. 核心入口文件是否仍带有作者署名；
  2. integrity.json（若存在）中登记的核心文件 SHA256 是否与当前文件一致。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from pathlib import Path

AUTHOR_BILI = "弑神者十香"
AUTHOR_GITHUB = "canglongfei"
VERSION = "2.0.2"
AUTHOR_LINE = "B站：{0}  |  GitHub：{1}".format(AUTHOR_BILI, AUTHOR_GITHUB)

BASE_DIR = Path(__file__).resolve().parent
BRAND_FILES = ("run_batch.py", "assemble.py", "text_to_json.py", "pipeline_gui.ps1")
INTEGRITY_NAME = "integrity.json"


def read_text(path):
    """读取文本（不修改文件）：按 BOM 判断 UTF-8/UTF-16，无 BOM 时 UTF-8 → GB18030。"""
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_brand(relative_path):
    """返回 (状态, 说明)。状态只会是 OK 或 MISSING。"""
    path = BASE_DIR / relative_path
    if not path.is_file():
        return "MISSING", "文件不存在"
    text = read_text(path)
    has_bili = AUTHOR_BILI in text
    has_github = AUTHOR_GITHUB in text
    if has_bili and has_github:
        return "OK", "署名完整"
    if has_bili or has_github:
        found = "B站署名" if has_bili else "GitHub 署名"
        return "OK", "仅找到{0}".format(found)
    return "MISSING", "未找到作者署名（{0} / {1}）".format(AUTHOR_BILI, AUTHOR_GITHUB)


def load_integrity():
    """读取 integrity.json，返回 (记录列表, 错误说明)。文件不存在时记录为 None。"""
    path = BASE_DIR / INTEGRITY_NAME
    if not path.is_file():
        return None, None
    try:
        data = json.loads(read_text(path))
    except (ValueError, OSError) as exc:
        return None, "integrity.json 解析失败：{0}".format(exc)
    entries = data.get("files") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return None, "integrity.json 格式无效（缺少 files 列表）"
    records = []
    for item in entries:
        if not isinstance(item, dict) or "path" not in item or "sha256" not in item:
            return None, "integrity.json 条目格式无效"
        records.append(item)
    return records, None


def check_integrity():
    """校验哈希，返回 (通过数, 被改动列表, 缺失列表, 错误说明)。"""
    records, error = load_integrity()
    if error:
        return 0, [], [], error
    if records is None:
        return 0, [], [], None
    ok = 0
    changed = []
    missing = []
    for item in records:
        relative_path = str(item.get("path", ""))
        path = BASE_DIR / relative_path
        if not path.is_file():
            missing.append(relative_path)
            continue
        expected = str(item.get("sha256", "")).strip().lower()
        if sha256_file(path) == expected:
            ok += 1
        else:
            changed.append(relative_path)
    return ok, changed, missing, None


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="品牌署名与文件完整性自检（只读，不修改任何文件）"
    )
    parser.add_argument("--check", action="store_true", help="执行自检（默认动作）")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="发现缺失署名或哈希不符时以退出码 1 结束（默认只警告，退出 0）",
    )
    args = parser.parse_args(argv)

    print("品牌检查 · V{0}".format(VERSION))
    print("  作者：{0}".format(AUTHOR_LINE))
    print("")

    problems = 0
    for relative_path in BRAND_FILES:
        status, detail = check_brand(relative_path)
        if status != "OK":
            problems += 1
        print("  [{0}] {1}  （{2}）".format(status, relative_path, detail))

    print("")
    records, load_error = load_integrity()
    if load_error:
        print("完整性检查：无法读取 integrity.json —— {0}".format(load_error))
        problems += 1
    elif records is None:
        print("完整性检查：SKIP（未找到 integrity.json；可运行 build_integrity.py 生成）")
    else:
        ok, changed, missing, error = check_integrity()
        print("完整性检查（integrity.json，共 {0} 个文件）：".format(len(records)))
        if error:
            print("  [WARN] {0}".format(error))
            problems += 1
        else:
            print("  [OK] {0} 个文件哈希一致".format(ok))
            for relative_path in changed:
                print("  [CHANGED] {0}  （SHA256 与 integrity.json 不一致）".format(relative_path))
            for relative_path in missing:
                print("  [MISSING] {0}  （登记于 integrity.json，但文件不存在）".format(relative_path))
            problems += len(changed) + len(missing)

    print("")
    if problems == 0:
        print("结果：OK")
        return 0

    if args.strict:
        print("结果：发现 {0} 项问题（strict 模式，退出码 1）".format(problems))
        return 1
    print("结果：发现 {0} 项问题（仅警告，退出码 0）".format(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
