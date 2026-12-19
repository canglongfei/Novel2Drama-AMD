# -*- coding: utf-8 -*-
"""build_integrity.py — 生成 integrity.json（核心文件 path + sha256）

只写 integrity.json，不改动任何源文件，也不联网。
修改核心文件后重新运行本脚本即可刷新基线。

用法：
  python build_integrity.py
  python build_integrity.py --output integrity.json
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
from datetime import datetime, timezone
from pathlib import Path

VERSION = "2.0.1"
BASE_DIR = Path(__file__).resolve().parent
INTEGRITY_NAME = "integrity.json"
CORE_FILES = (
    "run_batch.py",
    "assemble.py",
    "text_to_json.py",
    "check_faces.py",
    "shots_io.py",
    "pipeline_gui.ps1",
)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成核心文件 SHA256 清单 integrity.json")
    parser.add_argument("--output", default=INTEGRITY_NAME, help="输出文件名（默认 integrity.json）")
    args = parser.parse_args(argv)

    output_path = BASE_DIR / args.output
    entries = []
    missing = []
    for relative_path in CORE_FILES:
        path = BASE_DIR / relative_path
        if not path.is_file():
            missing.append(relative_path)
            continue
        entries.append(
            {
                "path": relative_path,
                "sha256": sha256_file(path),
                "size": path.stat().st_size,
            }
        )

    if missing:
        print("错误：找不到核心文件：{0}".format(", ".join(missing)))
        return 1

    generated_at = (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    data = {
        "project": "Novel2Drama Pipeline",
        "version": VERSION,
        "algorithm": "sha256",
        "generated_at": generated_at,
        "files": entries,
    }

    with output_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2))
        handle.write("\n")

    print("已生成 {0}（{1} 个文件，V{2}）".format(output_path, len(entries), VERSION))
    for entry in entries:
        print("  {0}  {1}".format(entry["sha256"][:16], entry["path"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
