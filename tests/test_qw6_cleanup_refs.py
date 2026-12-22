# -*- coding: utf-8 -*-
"""QW-6 离线测试：ensure_refs 记录本次用到的 novel_ref_*，cleanup_refs 清理陈旧参考图。

不导入 torch、不跑 ComfyUI、不联网，全部用 tempfile 模拟 ComfyUI/input 目录。
覆盖：集合内文件保留、集合外 novel_ref_* 删除、非 novel_ref_* 文件不动。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))

import run_batch  # noqa: E402

DUMMY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63fcffff3f0300050001a5f645400000000049454e44ae426082"
)


class TestCleanupRefs(unittest.TestCase):
    def setUp(self):
        run_batch._USED_REFS.clear()

    def tearDown(self):
        run_batch._USED_REFS.clear()

    def test_used_ref_kept_and_unused_ref_deleted(self):
        with tempfile.TemporaryDirectory() as td:
            comfy_input = Path(td) / "ComfyUI" / "input"
            comfy_input.mkdir(parents=True, exist_ok=True)
            (comfy_input / "novel_ref_hero.png").write_bytes(DUMMY_PNG)
            (comfy_input / "novel_ref_old.png").write_bytes(DUMMY_PNG)

            removed = run_batch.cleanup_refs(comfy_input, {"novel_ref_hero.png"}, None)

            self.assertEqual(removed, 1)
            self.assertTrue((comfy_input / "novel_ref_hero.png").is_file())
            self.assertFalse((comfy_input / "novel_ref_old.png").exists())

    def test_non_novel_ref_files_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            comfy_input = Path(td) / "ComfyUI" / "input"
            comfy_input.mkdir(parents=True, exist_ok=True)
            (comfy_input / "notes.txt").write_text("keep me", encoding="utf-8")
            # 前缀不匹配的参考图（缺 novel_ref_ 前缀）不在清理范围
            (comfy_input / "ref_hero.png").write_bytes(DUMMY_PNG)
            (comfy_input / "novel_ref_keep.png").write_bytes(DUMMY_PNG)
            sub = comfy_input / "novel_ref_sub"
            sub.mkdir()
            (sub / "novel_ref_inner.png").write_bytes(DUMMY_PNG)

            removed = run_batch.cleanup_refs(comfy_input, {"novel_ref_keep.png"}, None)

            self.assertEqual(removed, 0)
            self.assertTrue((comfy_input / "notes.txt").is_file())
            self.assertTrue((comfy_input / "ref_hero.png").is_file())
            self.assertTrue((comfy_input / "novel_ref_keep.png").is_file())
            # 非递归：子目录里的 novel_ref_* 不处理
            self.assertTrue((sub / "novel_ref_inner.png").is_file())

    def test_ensure_refs_records_used_names_and_cleanup_keeps_them(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            comfy_root = td / "ComfyUI"
            (comfy_root / "input").mkdir(parents=True)
            src = td / "hero.png"
            src.write_bytes(DUMMY_PNG)
            # 预置一个上一轮遗留的陈旧参考图
            (comfy_root / "input" / "novel_ref_stale.png").write_bytes(DUMMY_PNG)

            config = {"comfy_root": str(comfy_root)}
            shot = {"ref_image": str(src)}
            names = run_batch.ensure_refs(config, shot, None, allow_missing=False)

            self.assertEqual(names, ["novel_ref_hero.png"])
            self.assertIn("novel_ref_hero.png", run_batch._USED_REFS)
            self.assertTrue((comfy_root / "input" / "novel_ref_hero.png").is_file())

            removed = run_batch.cleanup_refs(
                comfy_root / "input", run_batch._USED_REFS, None
            )
            self.assertEqual(removed, 1)
            self.assertTrue((comfy_root / "input" / "novel_ref_hero.png").is_file())
            self.assertFalse((comfy_root / "input" / "novel_ref_stale.png").exists())


if __name__ == "__main__":
    unittest.main()
