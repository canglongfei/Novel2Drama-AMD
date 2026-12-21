"""config_check 离线测试。"""

import unittest

import config_check


def _valid_cfg(tmp="/tmp"):
    return {
        "comfy_root": tmp,
        "comfy_url": "http://127.0.0.1:8188",
        "paths": {"output": tmp + "/out"},
        "models": {"diffusion": "d.safetensors", "clip": "c.safetensors",
                   "video_vae": "v.safetensors", "audio_vae": "a.safetensors",
                   "lora": "l.safetensors"},
        "generation": {"fps": 24, "width": 768, "height": 512, "steps": 4},
        "llm": {"endpoints": [{"url": "http://127.0.0.1:1234/v1"}]},
    }


class TestConfigCheck(unittest.TestCase):
    def test_valid_config_passes(self):
        checks = config_check.validate_config(_valid_cfg())
        self.assertEqual([c for c in checks if c["level"] == "ERROR"], [])

    def test_missing_required_key(self):
        cfg = _valid_cfg()
        del cfg["models"]["diffusion"]
        checks = config_check.validate_config(cfg)
        self.assertTrue(any(c["field"] == "models.diffusion" and c["level"] == "ERROR" for c in checks))

    def test_bad_fps(self):
        cfg = _valid_cfg()
        cfg["generation"]["fps"] = "fast"
        checks = config_check.validate_config(cfg)
        self.assertTrue(any(c["field"] == "generation.fps" and c["level"] == "ERROR" for c in checks))

    def test_bad_profile(self):
        cfg = _valid_cfg()
        cfg["hardware"] = {"profile": "unknown"}
        checks = config_check.validate_config(cfg)
        self.assertTrue(any(c["field"] == "hardware.profile" and c["level"] == "ERROR" for c in checks))


if __name__ == "__main__":
    unittest.main()
