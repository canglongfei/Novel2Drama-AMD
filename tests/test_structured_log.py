# -*- coding: utf-8 -*-
"""结构化 JSONL 日志离线测试（不触 GPU / 不连真实 ComfyUI）。

覆盖：
  1. 端到端跑 run_batch.py --log-json，临时 JSONL 逐行可解析，且含 ISO8601 的
     ts 与 event；
  2. JsonlLog 五类事件（batch_start / shot_start / shot_done / shot_fail /
     batch_end）字段齐全；
  3. 日志路径不可写时不崩溃，IO 错误只 warn 一次。
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mock_comfyui import start_mock  # noqa: E402
from run_batch import JsonlLog  # noqa: E402

DUMMY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63fcffff3f0300050001a5f645400000000049454e44ae426082"
)


class TestJsonlLog(unittest.TestCase):
    def test_all_event_fields_complete(self):
        """五类事件的必备字段齐全（含 shot_fail）。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            jlog = JsonlLog(str(path))
            try:
                jlog.emit("batch_start", project="proj", total=3, start=1, end=0,
                          profile="rdna3_mid", wall_time=0.5)
                jlog.emit("shot_start", shot="001", seed=100, frames=5,
                          refs=["a.png", "b.png"])
                jlog.emit("shot_done", shot="001", duration_sec=2.0,
                          output="shot_001.mp4", size_bytes=1234, wall_time=2.0)
                jlog.emit("shot_fail", shot="002", attempt=2, error="boom",
                          wall_time=3.0)
                jlog.emit("batch_end", project="proj", done=1, failed=1,
                          elapsed_sec=3.0, exit_code=0)
            finally:
                jlog.close()

            events = {}
            for line in path.read_text(encoding="utf-8").splitlines():
                obj = json.loads(line)
                events[obj["event"]] = obj
            self.assertEqual(
                set(events),
                {"batch_start", "shot_start", "shot_done", "shot_fail", "batch_end"},
            )
            for key in ("project", "total", "start", "end", "profile", "wall_time"):
                self.assertIn(key, events["batch_start"], "batch_start 缺字段 " + key)
            for key in ("shot", "seed", "frames", "refs"):
                self.assertIn(key, events["shot_start"], "shot_start 缺字段 " + key)
            for key in ("shot", "duration_sec", "output", "size_bytes", "wall_time"):
                self.assertIn(key, events["shot_done"], "shot_done 缺字段 " + key)
            for key in ("shot", "attempt", "error", "wall_time"):
                self.assertIn(key, events["shot_fail"], "shot_fail 缺字段 " + key)
            for key in ("project", "done", "failed", "elapsed_sec", "exit_code"):
                self.assertIn(key, events["batch_end"], "batch_end 缺字段 " + key)

    def test_unwritable_path_does_not_crash(self):
        """日志路径不可写时不抛异常，IO 错误只 warn 一次。"""
        with tempfile.TemporaryDirectory() as tmp:
            # 用一个普通文件当目录，mkdir 必然失败（OSError）
            blocker = Path(tmp) / "not_a_dir"
            blocker.write_text("x", encoding="utf-8")
            bad = blocker / "events.jsonl"
            err = io.StringIO()
            jlog = JsonlLog(str(bad))
            with redirect_stderr(err):
                jlog.emit("batch_start", project="p", total=1, start=1, end=0,
                          profile="rdna3_mid", wall_time=0.0)
                jlog.emit("batch_end", project="p", done=0, failed=0,
                          elapsed_sec=0.0, exit_code=0)
            jlog.close()  # 不应抛异常
            self.assertIn("JSONL", err.getvalue())
            self.assertEqual(err.getvalue().count("JSONL"), 1, "IO 错误只应 warn 一次")


class TestLogJsonCli(unittest.TestCase):
    def test_cli_jsonl_lines_parseable(self):
        """端到端：--log-json 产出逐行可解析的 JSONL，事件字段齐全。"""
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
                    {"enabled": False, "probe": "", "min_free_gb": 0,
                     "poll_sec": 0.05, "shot_timeout_sec": 30}
                )
                cfg["generation"]["rdna3fa"] = False
                cfg["generation"]["face_guard"] = False
                (tmp / "config.json").write_text(
                    json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
                )

                ref = tmp / "hero.png"
                ref.write_bytes(DUMMY_PNG)
                shots = {
                    "project": "jsonltest",
                    "character_ref": str(ref),
                    "shots": [
                        {"id": "001", "duration": 5, "seed": 100,
                         "prompt": "a quiet courtyard at night, slow push-in"},
                    ],
                }
                shots_path = tmp / "shots.json"
                shots_path.write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")

                jsonl = tmp / "structured.jsonl"
                env = dict(os.environ)
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "run_batch.py"),
                        "--shots", str(shots_path),
                        "--config", str(tmp / "config.json"),
                        "--log-json", str(jsonl),
                    ],
                    cwd=str(ROOT), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", env=env, timeout=120,
                )
                self.assertEqual(proc.returncode, 0,
                                 "run_batch 失败：\n" + proc.stdout + "\n" + proc.stderr)
                self.assertTrue(jsonl.is_file(), "未生成 JSONL 日志")

                events = {}
                for line in jsonl.read_text(encoding="utf-8").splitlines():
                    obj = json.loads(line)          # 逐行可解析
                    self.assertIn("ts", obj)
                    self.assertIn("event", obj)
                    datetime.fromisoformat(obj["ts"])  # ISO8601 可解析
                    events.setdefault(obj["event"], []).append(obj)

                self.assertEqual(
                    set(events),
                    {"batch_start", "shot_start", "shot_done", "batch_end"},
                    "实际事件：" + ",".join(sorted(events)),
                )
                bs = events["batch_start"][0]
                for key in ("project", "total", "start", "end", "profile", "wall_time"):
                    self.assertIn(key, bs, "batch_start 缺字段 " + key)
                self.assertEqual(bs["project"], "jsonltest")
                self.assertEqual(bs["total"], 1)

                ss = events["shot_start"][0]
                for key in ("shot", "seed", "frames", "refs"):
                    self.assertIn(key, ss, "shot_start 缺字段 " + key)
                self.assertEqual(ss["shot"], "001")
                self.assertEqual(ss["seed"], 100)

                sd = events["shot_done"][0]
                for key in ("shot", "duration_sec", "output", "size_bytes", "wall_time"):
                    self.assertIn(key, sd, "shot_done 缺字段 " + key)
                self.assertEqual(sd["shot"], "001")
                self.assertGreater(sd["size_bytes"], 0)

                be = events["batch_end"][0]
                for key in ("project", "done", "failed", "elapsed_sec", "exit_code"):
                    self.assertIn(key, be, "batch_end 缺字段 " + key)
                self.assertEqual(be["project"], "jsonltest")
                self.assertEqual(be["done"], 1)
                self.assertEqual(be["failed"], 0)
                self.assertEqual(be["exit_code"], 0)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
