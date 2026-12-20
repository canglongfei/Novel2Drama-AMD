"""doctor.py 离线测试（不启动 ComfyUI、不联网）。"""

import json
import tempfile
import unittest
from pathlib import Path

import doctor


class TestDoctor(unittest.TestCase):
    def test_python_check_is_pass(self):
        c = doctor.check_python()
        self.assertEqual(c["status"], "PASS")

    def test_config_missing_is_fail(self):
        checks = doctor.check_config(Path(tempfile.gettempdir()) / "no-such-config.json")
        self.assertTrue(any(c["status"] == "FAIL" and c["name"] == "config.json" for c in checks))

    def test_config_valid_placeholder_warns(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.json"
            p.write_text(json.dumps({"comfy_root": td, "tts": {"xfyun": {"app_id": "YOUR_ID"}}}),
                         encoding="utf-8")
            checks = doctor.check_config(p)
            by = {c["name"]: c for c in checks}
            self.assertEqual(by["config.json"]["status"], "PASS")
            self.assertEqual(by["credentials"]["status"], "WARN")
            self.assertEqual(by["comfy_root"]["status"], "PASS")

    def test_collect_checks_shape(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.json"
            p.write_text("{}", encoding="utf-8")
            checks = doctor.collect_checks(p, probe_port=False)
            self.assertGreaterEqual(len(checks), 6)
            for c in checks:
                self.assertIn(c["status"], {"PASS", "WARN", "FAIL"})
                self.assertTrue(c["name"])


if __name__ == "__main__":
    unittest.main()
