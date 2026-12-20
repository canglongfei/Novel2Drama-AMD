"""assemble.py 配置惰性加载测试（不调用 ffmpeg）。"""

import json
import tempfile
import unittest
from pathlib import Path

import assemble


class TestAssembleConfig(unittest.TestCase):
    def test_load_config_updates_globals(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.json"
            p.write_text(json.dumps({"tts": {"engine": "edge", "edge": {"narrator_rate": "+5%"}}}),
                         encoding="utf-8")
            cfg = assemble.load_config(p)
            self.assertEqual(cfg["tts"]["engine"], "edge")
            self.assertEqual(assemble.TTS["engine"], "edge")

    def test_missing_config_gives_readable_exit(self):
        with self.assertRaises(SystemExit) as ctx:
            assemble.load_config(Path(tempfile.gettempdir()) / "no-such-config.json")
        self.assertIn("找不到配置文件", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
