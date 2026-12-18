# -*- coding: utf-8 -*-
"""硬件档位（D3）自检：文件合法性、合并优先级、低档安全降级。"""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

import hw_profile

ROOT = Path(__file__).resolve().parents[1]


def base_config():
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))


class TestProfiles(unittest.TestCase):
    def test_all_profile_files_valid(self):
        names = hw_profile.list_profiles()
        self.assertIn("rdna3_high", names)
        self.assertIn("rdna3_mid", names)
        self.assertIn("rdna3_low", names)
        self.assertIn("nvidia_infra", names)
        for name in names:
            prof = hw_profile.load_profile(name)
            self.assertEqual(prof["name"], name)
            self.assertTrue(prof.get("description"))
            batch = prof.get("batch") or {}
            for key in ("max_batch_5s", "max_batch_short", "max_frames_warn"):
                self.assertIsInstance(batch.get(key), int, "{0}.{1} 必须是整数".format(name, key))

    def test_apply_mid(self):
        cfg = copy.deepcopy(base_config())
        prof = hw_profile.apply_profile(cfg, "rdna3_mid")
        self.assertEqual(prof["name"], "rdna3_mid")
        self.assertTrue(cfg["generation"]["rdna3fa"])
        self.assertFalse(cfg["generation"]["sla"]["enabled"])
        self.assertEqual(cfg["hardware"]["profile"], "rdna3_mid")

    def test_apply_low_disables_acceleration_and_shrinks_batch(self):
        cfg = copy.deepcopy(base_config())
        hw_profile.apply_profile(cfg, "rdna3_low")
        self.assertFalse(cfg["generation"]["rdna3fa"])
        self.assertFalse(cfg["generation"]["sla"]["enabled"])
        self.assertEqual(cfg["hardware"]["max_batch_5s"], 1)
        self.assertEqual(cfg["hardware"]["max_batch_short"], 2)
        self.assertEqual(cfg["hardware"]["max_frames_warn"], 120)

    def test_apply_nvidia_infra(self):
        cfg = copy.deepcopy(base_config())
        hw_profile.apply_profile(cfg, "nvidia_infra")
        self.assertFalse(cfg["generation"]["rdna3fa"])
        self.assertFalse(cfg["generation"]["sla"]["enabled"])
        self.assertEqual(cfg["hardware"]["backend"], "cuda")

    def test_high_enables_sla(self):
        cfg = copy.deepcopy(base_config())
        hw_profile.apply_profile(cfg, "rdna3_high")
        self.assertTrue(cfg["generation"]["sla"]["enabled"])
        self.assertTrue(cfg["generation"]["rdna3fa"])

    def test_invalid_name_rejected(self):
        with self.assertRaises(ValueError):
            hw_profile.load_profile("../config")
        with self.assertRaises((ValueError, FileNotFoundError)):
            hw_profile.load_profile("no_such_profile")

    def test_config_default_profile_exists(self):
        cfg = base_config()
        profile = cfg["hardware"]["profile"]
        self.assertIn(profile, hw_profile.list_profiles())


if __name__ == "__main__":
    unittest.main()
