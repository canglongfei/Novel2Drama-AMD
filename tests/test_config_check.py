# -*- coding: utf-8 -*-
"""config_check.py 离线测试（不导入 torch / ComfyUI，不联网）。

覆盖：合法配置 PASS、缺必需键 ERROR、fps 非法 ERROR、profile 非法 ERROR。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))

import config_check  # noqa: E402


def _valid_config(td: str) -> dict:
    """一份满足全部必需键与取值范围的合法配置（路径用临时目录）。"""
    out_dir = os.path.join(td, "output")
    return {
        "comfy_url": "http://127.0.0.1:8188",
        "comfy_root": td,
        "models": {
            "diffusion": "d.safetensors",
            "clip": "c.safetensors",
            "video_vae": "v.safetensors",
            "audio_vae": "a.safetensors",
            "lora": "l.safetensors",
        },
        "generation": {"width": 768, "height": 512, "steps": 4, "fps": 24},
        "hardware": {"profile": "rdna3_mid"},
        "paths": {"output": out_dir, "refs": os.path.join(td, "refs"), "logs": os.path.join(td, "logs")},
        "llm": {"endpoints": ["http://127.0.0.1:1234/v1"]},
        "tts": {"engine": "edge"},
    }


class TestValidateConfig(unittest.TestCase):
    def test_valid_config_has_no_error(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            issues = config_check.validate_config(cfg)
            errors = [i for i in issues if i["level"] == "ERROR"]
            self.assertEqual(errors, [], "合法配置不应报 ERROR：{0}".format(errors))

    def test_missing_required_key_reports_error(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            del cfg["models"]["diffusion"]
            issues = config_check.validate_config(cfg)
            fields = [i["field"] for i in issues if i["level"] == "ERROR"]
            self.assertIn("models.diffusion", fields)

    def test_invalid_fps_reports_error(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            cfg["generation"]["fps"] = "24"
            issues = config_check.validate_config(cfg)
            fps_errors = [i for i in issues if i["level"] == "ERROR" and i["field"] == "generation.fps"]
            self.assertEqual(len(fps_errors), 1, issues)

    def test_invalid_profile_reports_error(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            cfg["hardware"]["profile"] = "not_a_profile"
            issues = config_check.validate_config(cfg)
            prof_errors = [i for i in issues if i["level"] == "ERROR" and i["field"] == "hardware.profile"]
            self.assertEqual(len(prof_errors), 1, issues)


class TestCli(unittest.TestCase):
    def _write(self, td, cfg):
        p = Path(td) / "config.json"
        p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return p

    def test_cli_valid_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, _valid_config(td))
            rc = config_check.main(["--config", str(p)])
            self.assertEqual(rc, 0)

    def test_cli_error_exits_one(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            cfg["generation"]["fps"] = 0
            p = self._write(td, cfg)
            rc = config_check.main(["--config", str(p)])
            self.assertEqual(rc, 1)

    def test_cli_json_output(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _valid_config(td)
            cfg["generation"]["fps"] = 0
            p = self._write(td, cfg)
            rc = config_check.main(["--config", str(p), "--json"])
            self.assertEqual(rc, 1)
            # --json 走 print，能跑通即说明结构可序列化


if __name__ == "__main__":
    unittest.main()
