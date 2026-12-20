"""plugin_loader 离线测试。"""

import json
import tempfile
import unittest
from pathlib import Path

import plugin_loader as pl


def _write_plugin(root: Path, name="p1", **over):
    d = root / name
    d.mkdir(parents=True)
    manifest = {
        "name": name, "version": "0.1.0", "api_version": pl.PLUGIN_API_VERSION,
        "entry": "plugin.py", "license": "MIT", "description": "test",
    }
    manifest.update(over)
    if manifest.get("entry"):
        (d / manifest["entry"]).write_text(
            "def register(api):\n    api.register_hook('on_load', lambda p=None: 'ok')\n",
            encoding="utf-8")
    (d / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return d


class TestPluginLoader(unittest.TestCase):
    def test_discover_example(self):
        plugins, errors = pl.discover()
        names = {p.name for p in plugins}
        self.assertIn("example_logger", names)
        self.assertEqual(errors, [])

    def test_missing_license_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            _write_plugin(Path(td), "bad", license="")
            _, errors = pl.discover(Path(td))
            self.assertTrue(errors)

    def test_api_version_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            _write_plugin(Path(td), "old", api_version=999)
            _, errors = pl.discover(Path(td))
            self.assertTrue(any("api_version" in e for e in errors))

    def test_load_and_run_hook(self):
        with tempfile.TemporaryDirectory() as td:
            _write_plugin(Path(td), "ok")
            loaded, errors, names = pl.load_plugins(Path(td), enabled=["ok"])
            self.assertEqual(errors, [])
            self.assertIn("ok", loaded)
            out = pl.run_hook(loaded, "on_load", None)
            self.assertTrue(out)


if __name__ == "__main__":
    unittest.main()
