#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把长篇中文小说按“份数”切成多个小 txt，便于 LM Studio 逐份转 JSON。

用法：
    python split_novel.py --input 第一章.txt --parts 10 --outdir 输出目录
    python split_novel.py --input 第一章.txt --parts 10 --outdir 输出目录 --prefix 第一章
    python split_novel.py --input 第一章.txt --outdir 输出目录          # 自动按每份 500 字
    python split_novel.py --input 第一章.txt --chars-per-part 800 --outdir 输出目录

规则：
    * 优先在句末标点（。！？!?…… 等）之后切分，避免把一句话拦腰截断；
    * 每份按剩余字数动态取最接近平均值的边界，长度尽量均衡；
    * 不指定 --parts 时按 --chars-per-part（默认 500）自动定份数：
      parts = max(1, ceil(总字数 / 每份字数))，并限制在 1~50 份；
      --parts 与 --chars-per-part 同时给出时以 --parts 为准；
    * 输出 <outdir>/<prefix>（1）.txt …… <prefix>（N）.txt；
    * 同时写 <outdir>/切割清单.json，记录来源、份数、定份模式（manual/auto）、
      chars_per_part、每份文件名与字数；
    * 标准输出最后一行固定为 "OK <outdir> <N>"，前面逐行输出各份路径，便于 GUI 解析。

只依赖 Python 标准库。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from bisect import bisect_left
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

DEFAULT_PARTS = 10
DEFAULT_CHARS_PER_PART = 500
MIN_PARTS = 2
MAX_PARTS = 50
MANIFEST_NAME = "切割清单.json"

# 句末标点。ASCII 句点会在 _is_sentence_end_at 中单独判断，避免误切小数/网址。
SENTENCE_END_CHARS = frozenset("。！？!?…⋯")
# 句末标点后面可能紧跟的引号、括号等闭合符号。
CLOSING_CHARS = frozenset("”’\"'」』】》〉）〕〗〙〛")
# Windows 文件名中不允许出现的字符。
INVALID_PREFIX_CHARS = frozenset('<>:"/\\|?*')


class SplitError(Exception):
    """可直接展示给用户的切分错误。"""


def _read_novel(path: Path) -> str:
    """读取小说文本。

    先按 UTF-8（兼容 BOM）读取，失败后回退 GBK。换行统一为 LF，
    这样清单中的字数与写出的内容保持一致。
    """
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SplitError(f"无法读取输入文件：{path}（{exc}）") from exc

    decode_errors: List[str] = []
    text = ""
    decoded = False
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(encoding)
            decoded = True
            break
        except UnicodeDecodeError as exc:
            decode_errors.append(f"{encoding} 在字节 {exc.start} 处失败")

    if not decoded:
        raise SplitError(
            "输入文件无法按 UTF-8 或 GBK 解码：" + "；".join(decode_errors)
        )

    # Windows 记事本常见 CRLF；个别旧文件可能是 CR。统一成 LF。
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise SplitError(f"输入文件为空或只有空白字符：{path}")
    return text


def _is_sentence_end_at(text: str, index: int) -> bool:
    """判断 text[index] 是否可作为句末。

    中文标点直接算句末；ASCII 句点只有在连续两个以上，或后面是空白、
    结束、闭合符号时才认作句末，避免把 3.14、example.com 切开。
    """
    char = text[index]
    if char in SENTENCE_END_CHARS:
        return True
    if char != ".":
        return False

    end = index
    while end < len(text) and text[end] == ".":
        end += 1
    if end - index >= 2:
        return True
    return (
        end >= len(text)
        or text[end].isspace()
        or text[end] in CLOSING_CHARS
    )


def _split_sentence_units(text: str) -> List[str]:
    """按句末标点切出句子单元，所有单元拼起来与原文完全一致。

    每条单元包含句末标点、紧随其后的闭合引号/括号以及尾随空白。
    """
    units: List[str] = []
    start = 0
    index = 0
    length = len(text)

    while index < length:
        if not _is_sentence_end_at(text, index):
            index += 1
            continue

        # 吃掉连续的句末标点（例如“！？”、“……”）与 ASCII 点号。
        while index < length and (
            text[index] in SENTENCE_END_CHARS or text[index] == "."
        ):
            index += 1
        # 吃掉紧跟的右引号、右括号等。
        while index < length and text[index] in CLOSING_CHARS:
            index += 1
        # 把句后的空白（含换行）归入本句，保证原文不丢字符。
        while index < length and text[index].isspace():
            index += 1

        units.append(text[start:index])
        start = index

    if start < length:
        units.append(text[start:])
    return units or [text]


def _ensure_enough_units(units: Sequence[str], parts: int) -> Tuple[List[str], bool]:
    """保证单元数不少于份数。

    正常小说句末标点足够时不会进入这里。若通篇缺少标点，则优先按换行、
    再按字符中点切分最长的单元。返回 (单元列表, 是否使用了退化切分)。
    """
    result = list(units)
    used_fallback = False

    while len(result) < parts:
        # 每次拆最长单元，能让退化切分的各块尽量均匀。
        longest_index = max(range(len(result)), key=lambda i: len(result[i]))
        unit = result[longest_index]
        if len(unit) < 2:
            # 输入总长度 >= 份数时理论上不会走到这里。
            break

        middle = len(unit) // 2
        split_at = middle

        newline_positions = [
            pos + 1
            for pos, char in enumerate(unit)
            if char == "\n" and 0 < pos + 1 < len(unit)
        ]
        if newline_positions:
            nearest = min(newline_positions, key=lambda pos: abs(pos - middle))
            # 只有换行离中点不太远时才采用，避免切出“一个字 + 一大块”。
            if abs(nearest - middle) <= max(2, len(unit) // 5):
                split_at = nearest

        split_at = max(1, min(split_at, len(unit) - 1))
        result[longest_index : longest_index + 1] = [
            unit[:split_at],
            unit[split_at:],
        ]
        used_fallback = True

    return result, used_fallback


def _partition_units(units: Sequence[str], parts: int) -> List[str]:
    """把连续单元合并成指定份数，份与份之间按字数尽量均匀。"""
    if len(units) < parts:
        raise SplitError(
            f"内部错误：可用切分单元只有 {len(units)} 个，少于份数 {parts}"
        )

    prefix = [0]
    for unit in units:
        prefix.append(prefix[-1] + len(unit))

    unit_count = len(units)
    total_chars = prefix[-1]
    groups: List[str] = []
    start = 0

    for part_index in range(parts):
        remaining_parts = parts - part_index
        if remaining_parts == 1:
            end = unit_count
        else:
            remaining_chars = total_chars - prefix[start]
            # 当前份的理想结束位置：剩余内容按剩余份数均分。
            target = prefix[start] + remaining_chars / remaining_parts
            low = start + 1
            high = unit_count - (remaining_parts - 1)

            insert_at = bisect_left(prefix, target, low, high + 1)
            candidates = [pos for pos in (insert_at - 1, insert_at) if low <= pos <= high]
            if not candidates:
                # 理论上不会发生，保留一个安全兜底。
                end = min(max(int(round(target)), low), high)
            else:
                # 距离目标最近者优先；距离相同时取更靠前的边界。
                end = min(candidates, key=lambda pos: (abs(prefix[pos] - target), pos))

        if end <= start:
            raise SplitError("内部错误：切分边界没有向前推进")
        groups.append("".join(units[start:end]))
        start = end

    if sum(len(group) for group in groups) != total_chars:
        raise SplitError("内部错误：切分后字数与原文不一致")
    return groups


def _same_path(left: Path, right: Path) -> bool:
    """按 Windows 的大小写规则比较两个路径是否为同一个文件。"""
    return os.path.normcase(os.path.abspath(str(left))) == os.path.normcase(
        os.path.abspath(str(right))
    )


def _validate_prefix(prefix: str) -> str:
    prefix = prefix.strip()
    if not prefix:
        raise SplitError("--prefix 不能为空")
    bad_chars = sorted({char for char in prefix if char in INVALID_PREFIX_CHARS})
    if bad_chars:
        raise SplitError(
            "--prefix 含有文件名不允许的字符：" + " ".join(repr(char) for char in bad_chars)
        )
    return prefix


def _write_utf8(path: Path, text: str) -> None:
    """以 UTF-8（无 BOM）写出，固定使用 LF，避免 Windows 自动转成 CRLF。"""
    try:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as exc:
        raise SplitError(f"写入文件失败：{path}（{exc}）") from exc


def _write_manifest(path: Path, payload: dict) -> None:
    try:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except OSError as exc:
        raise SplitError(f"写入切割清单失败：{path}（{exc}）") from exc


def split_novel(
    input_path: Path,
    outdir: Path,
    requested_parts: Optional[int],
    prefix: Optional[str] = None,
    chars_per_part: int = 0,
) -> List[Path]:
    """执行切分并返回各份文件路径。

    这个函数不打印业务信息，方便被其他脚本调用；命令行入口负责输出
    “OK ...” 与逐行路径。
    """
    if requested_parts is not None and not (MIN_PARTS <= requested_parts <= MAX_PARTS):
        raise SplitError(f"--parts 必须在 {MIN_PARTS}~{MAX_PARTS} 之间，当前为 {requested_parts}")

    source = input_path.expanduser().resolve()
    if not source.exists():
        raise SplitError(f"输入文件不存在：{source}")
    if not source.is_file():
        raise SplitError(f"输入路径不是文件：{source}")

    text = _read_novel(source)
    total_chars = len(text)

    if requested_parts is not None:
        parts = requested_parts
        mode = "manual"
        used_chars_per_part = chars_per_part
        if chars_per_part > 0:
            print(
                "提示：--parts 与 --chars-per-part 同时给出，以 --parts 为准。",
                file=sys.stderr,
            )
    else:
        # 自动定份数：每份约 chars_per_part 字，向上取整，限制在 1~MAX_PARTS。
        effective_cpp = chars_per_part if chars_per_part > 0 else DEFAULT_CHARS_PER_PART
        parts = max(1, -(-total_chars // effective_cpp))
        parts = min(parts, MAX_PARTS)
        mode = "auto"
        used_chars_per_part = effective_cpp

    if total_chars < parts:
        # 每个文件至少要有内容，份数不能超过总字数。
        parts = max(1, total_chars)
        print(
            f"提示：总字数 {total_chars} 少于请求份数 {requested_parts}，"
            f"已自动改为 {parts} 份。",
            file=sys.stderr,
        )

    prefix_text = _validate_prefix(prefix if prefix is not None else source.stem)

    try:
        output_dir = outdir.expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SplitError(f"无法创建输出目录：{outdir}（{exc}）") from exc
    if not output_dir.is_dir():
        raise SplitError(f"输出路径不是目录：{output_dir}")

    units = _split_sentence_units(text)
    units, used_fallback = _ensure_enough_units(units, parts)
    if used_fallback:
        print(
            "提示：句末标点不足，部分切分退化为段落或字符边界。",
            file=sys.stderr,
        )

    groups = _partition_units(units, parts)

    output_paths: List[Path] = []
    for index in range(1, parts + 1):
        destination = output_dir / f"{prefix_text}（{index}）.txt"
        if _same_path(destination, source):
            raise SplitError(f"输出文件会覆盖输入文件，已中止：{destination}")
        output_paths.append(destination)

    manifest_path = output_dir / MANIFEST_NAME
    if _same_path(manifest_path, source):
        raise SplitError(f"切割清单会覆盖输入文件，已中止：{manifest_path}")

    for destination, body in zip(output_paths, groups):
        _write_utf8(destination, body)

    manifest_payload = {
        "source": str(source),
        "parts": parts,
        "mode": mode,
        "chars_per_part": used_chars_per_part,
        "total_chars": total_chars,
        "files": [
            {"file": destination.name, "chars": len(body)}
            for destination, body in zip(output_paths, groups)
        ],
    }
    _write_manifest(manifest_path, manifest_payload)
    return output_paths


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="把长篇小说 txt 按份数切分，供 LM Studio 逐份转 JSON。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--input", required=True, help="输入小说 txt 文件")
    parser.add_argument(
        "--parts",
        type=int,
        default=None,
        help=f"切分份数（{MIN_PARTS}~{MAX_PARTS}）；不指定时按 --chars-per-part 自动计算",
    )
    parser.add_argument(
        "--chars-per-part",
        type=int,
        default=0,
        help="自动模式的每份目标字数（默认 500）；与 --parts 同时给出时以 --parts 为准",
    )
    parser.add_argument("--outdir", required=True, help="输出目录（自动创建）")
    parser.add_argument(
        "--prefix",
        default=None,
        help="输出文件名前缀，默认使用输入文件名（不含 .txt）",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.parts is not None and not (MIN_PARTS <= args.parts <= MAX_PARTS):
        parser.error(f"--parts 必须在 {MIN_PARTS}~{MAX_PARTS} 之间")
    if args.chars_per_part < 0:
        parser.error("--chars-per-part 不能为负数")

    try:
        output_paths = split_novel(
            input_path=Path(args.input),
            outdir=Path(args.outdir),
            requested_parts=args.parts,
            chars_per_part=args.chars_per_part,
            prefix=args.prefix,
        )
    except SplitError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    outdir_text = str(Path(args.outdir).expanduser().resolve())
    for path in output_paths:
        print(str(path))
    # 固定格式的最后一行，GUI 可以据此确认成功并取得目录与份数。
    print(f"OK {outdir_text} {len(output_paths)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
