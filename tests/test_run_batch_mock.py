# -*- coding: utf-8 -*-
"""无 GPU 端到端：mock ComfyUI + run_batch.py 真跑一遍（假视频文件回放）。

验证：参数解析 → build_prompt → POST /prompt → /history 轮询 → 输出文件收集 → /free
不接触 GPU，不请求真实 ComfyUI。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mock_comfyui import start_mock

ROOT = Path(__file__).resolve().parents[1]

DUMMY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63fcffff3f0300050001a5f645400000000049454e44ae426082"
)


class TestRunBatchMock(unittest.TestCase):
    def test_one_shot_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            comfy_root = tmp / "ComfyUI"
            out_root = tmp / "out"
            server, state, base = start_mock(output_root=comfy_root)
            try:
                cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
                cfg["comfy_url"] = base
                cfg["comfy_root"] = str(comfy_root)
                cfg["paths"] = {
                    "refs": "refs",
                    "output": str(out_root),
                    "logs": str(tmp / "logs"),
                }
                cfg["guard"].update(
                    {"enabled": False, "probe": "", "min_free_gb": 0, "poll_sec": 0.05, "shot_timeout_sec": 30}
                )
                cfg["generation"]["rdna3fa"] = False
                cfg["generation"]["face_guard"] = False
                (tmp / "config.json").write_text(
                    json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
                )

                ref = tmp / "hero.png"
                ref.write_bytes(DUMMY_PNG)
                shots = {
                    "project": "mocktest",
                    "character_ref": str(ref),
                    "style": "cinematic Chinese period drama",
                    "shots": [
                        {
                            "id": "001",
                            "duration": 5,
                            "seed": 100,
                            "prompt": "a quiet courtyard at night, slow push-in",
                            "narration": "测试镜头。",
                            "emotion": "平静",
                        }
                    ],
                }
                shots_path = tmp / "shots.json"
                shots_path.write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")

                env = dict(os.environ)
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "run_batch.py"),
                        "--shots",
                        str(shots_path),
                        "--config",
                        str(tmp / "config.json"),
                    ],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    timeout=120,
                )
                self.assertEqual(proc.returncode, 0, "run_batch 失败：\n" + proc.stdout + "\n" + proc.stderr)
                self.assertEqual(len(state.prompts), 1, "mock 没收到 /prompt 请求")
                result = out_root / "mocktest" / "shot_001.mp4"
                self.assertTrue(result.is_file(), "未收集到输出文件：" + str(result))
                self.assertTrue(result.read_bytes().startswith(b"\x00\x00\x00\x18ftyp"))
                self.assertGreaterEqual(state.free_hits, 1, "批次结束应调用 /free")
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
