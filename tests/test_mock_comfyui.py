# -*- coding: utf-8 -*-
"""验证 mock ComfyUI 的接口契约（无需 GPU）。"""
from __future__ import annotations

import json
import unittest
import urllib.request

from mock_comfyui import start_mock


def http_get(url, raw=False):
    with urllib.request.urlopen(url, timeout=5) as resp:
        data = resp.read()
    return data if raw else json.loads(data.decode("utf-8"))


def http_post(url, payload):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


class TestMockComfyUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.state, cls.base = start_mock()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_system_stats(self):
        data = http_get(self.base + "/system_stats")
        self.assertIn("system", data)
        self.assertIn("comfyui_version", data["system"])

    def test_prompt_and_history_and_view(self):
        prompt_id = http_post(
            self.base + "/prompt", {"prompt": {"1": {"class_type": "KSampler"}}}
        )["prompt_id"]
        history = http_get(self.base + "/history/" + prompt_id)
        self.assertIn(prompt_id, history)
        record = history[prompt_id]
        self.assertTrue(record["status"]["completed"])
        filename = record["outputs"]["9"]["images"][0]["filename"]
        self.assertTrue(filename.endswith(".mp4"))
        video = http_get(self.base + "/view?filename=" + filename + "&subfolder=mock", raw=True)
        self.assertTrue(video.startswith(b"\x00\x00\x00\x18ftyp"))

    def test_free(self):
        http_post(self.base + "/free", {})
        self.assertGreaterEqual(self.state.free_hits, 1)

    def test_unknown_path_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            http_get(self.base + "/nope")
        try:
            self.assertEqual(ctx.exception.code, 404)
        finally:
            ctx.exception.close()


if __name__ == "__main__":
    unittest.main()
