# -*- coding: utf-8 -*-
"""开源基线自检：结构、脱敏、JSON、语法、完整性、品牌、变体一致性。

运行：python -m unittest discover -s tests -v
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_ROOT = {
    "0_启动ComfyUI.bat",
    "1_生成参考图.bat",
    "2_批量生成视频.bat",
    "3_拼接字幕.bat",
    "启动流水线.bat",
    "启动流水线_V2.bat",
    "pipeline_gui.ps1",
    "proc_ctl.ps1",
    "runner.py",
    "run_batch.py",
    "assemble.py",
    "upscale_video.py",
    "still_to_video.py",
    "import_storyboard.py",
    "make_character_ref.py",
    "make_face_ref.py",
    "shots_io.py",
    "fix_framing.py",
    "recut_shots.py",
    "preview_tts.py",
    "face_swap_video.py",
    "restore_face.py",
    "restore_faces_detailer.py",
    "check_faces.py",
    "text_to_json.py",
    "tts_xfyun.py",
    "split_novel.py",
    "brand_guard.py",
    "build_integrity.py",
    "hw_profile.py",
    "config.json",
    "llm_prompt_zh.example.txt",
    "shots.example.json",
    "LICENSE",
    "NOTICE",
    "VERSION",
    "README.md",
    "README_zh.md",
    "VARIANT.txt",
    ".gitignore",
    ".gitattributes",
    "integrity.json",
}

# 注意：敏感字面量拆开拼接，避免测试文件自己命中隐私扫描
SECRET_PATTERNS = [
    "df5" + "acf0d",
    "475235f2" + "682d008b28b0c4771c1a43c1",
    "OGZlZTNk" + "ZjZkZWRjMTM5NDkyZjNmZGE2",
    "ak-T5PqYCzxLFY7R23M4xczLUHyOFPD" + "MmUn",
    "f89604d8" + "cec0e9e6ad5a01e4571684843ebf64d8f8993b1a46bd78cabb9dc4a5",
]

FORBIDDEN = [
    (re.compile("G:" + r"[\\/]"), "本机 G 盘绝对路径"),
    (re.compile("D:" + r"[\\/]"), "本机 D 盘绝对路径"),
    (re.compile("C:" + r"[\\/]+Users[\\/]+" + "371" + "74"), "本机用户目录"),
    (re.compile("371" + "74"), "本机用户名"),
    (re.compile("F:" + r"[\\/]" + "开源"), "本机构建路径"),
    (re.compile("荧惑" + "守心"), "个人小说项目名"),
    (re.compile("gui" + "yun"), "个人角色文件名"),
    (re.compile("AIModels"), "本机 Python 安装路径"),
]

SKIP_DIRS = {".git", "__pycache__", "tests"}
SKIP_EXTS = {".mp4", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".zip", ".pyc", ".exe"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_release_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        yield path, rel


def read_text_auto(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


class TestStructure(unittest.TestCase):
    def test_required_files_present(self):
        actual = {p.name for p in ROOT.iterdir() if p.is_file()}
        missing = sorted(EXPECTED_ROOT - actual)
        self.assertEqual(missing, [], "缺少：" + repr(missing))

    def test_no_private_or_temp_artifacts(self):
        forbidden_names = {"license.json", "ui_scale.txt"}
        forbidden_dirs = {"dist", "refs", "models", "logs", "tts_demo", "_repo_scan"}
        for entry in ROOT.iterdir():
            if entry.name in forbidden_names:
                self.fail("不应发布：" + entry.name)
            if entry.is_dir() and entry.name in forbidden_dirs:
                self.fail("不应发布目录：" + entry.name)
            if entry.is_file() and entry.name.startswith("_"):
                self.fail("不应发布临时文件：" + entry.name)

    def test_gitignore_covers_runtime_artifacts(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8-sig")
        for item in ("__pycache__/", "logs/", "refs/", "models/", "tts_demo/", "ui_scale.txt"):
            self.assertIn(item, text, ".gitignore 缺少：" + item)


class TestPrivacy(unittest.TestCase):
    def test_no_real_secrets(self):
        for path, rel in iter_release_files():
            if path.suffix.lower() in SKIP_EXTS:
                continue
            text = read_text_auto(path)
            for needle in SECRET_PATTERNS:
                self.assertNotIn(needle, text, "真实凭据残留：{0} @ {1}".format(needle[:8] + "…", rel))

    def test_no_local_paths(self):
        for path, rel in iter_release_files():
            if path.suffix.lower() in SKIP_EXTS:
                continue
            text = read_text_auto(path)
            for pattern, label in FORBIDDEN:
                self.assertIsNone(pattern.search(text), "{0} 残留：{1}".format(label, rel))

    def test_llm_prompt_sanitized(self):
        text = (ROOT / "llm_prompt_zh.example.txt").read_text(encoding="utf-8-sig")
        self.assertLess(len(text), 1500, "llm_prompt_zh.example.txt 仍像完整内部提示词")
        self.assertNotIn("【节奏：慢、细、多】", text)
        self.assertNotIn("medium close-up", text.lower())
        self.assertIn("<<<在这里粘贴小说>>>", text)

    def test_config_credentials_are_placeholders(self):
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
        xfyun = cfg["tts"]["xfyun"]
        for key in ("app_id", "api_key", "api_secret"):
            self.assertTrue(
                xfyun[key].startswith("YOUR_"), "{0} 不是占位符：{1}".format(key, xfyun[key])
            )
        self.assertNotIn("api_password", xfyun, "未使用的 api_password 应已删除（05_sensitive #4）")
        self.assertFalse(cfg["guard"]["enabled"], "guard.enabled 应默认关闭")
        self.assertEqual(cfg["guard"]["probe"], "", "guard.probe 应为空")
        self.assertTrue(cfg["comfy_root"].startswith("C:/ComfyUI"), cfg["comfy_root"])

    def test_readme_zh_credentials_removed(self):
        text = (ROOT / "README_zh.md").read_text(encoding="utf-8-sig")
        self.assertNotIn("已配好", text)
        self.assertIn("YOUR_", text, "README_zh 应说明凭据是占位符")
        self.assertIn("配置", text)

    def test_no_license_tooling_imports(self):
        needle = "license_" + "guard"
        for path, rel in iter_release_files():
            if path.suffix.lower() not in {".py", ".ps1"}:
                continue
            self.assertNotIn(needle, read_text_auto(path), "不应引用分发授权工具：{0}".format(rel))


class TestVariant(unittest.TestCase):
    def test_variant_and_config_consistent(self):
        variant = (ROOT / "VARIANT.txt").read_text(encoding="utf-8-sig")
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
        if "AMD" in variant and "NVIDIA" not in variant:
            self.assertTrue(cfg["generation"]["rdna3fa"], "A 卡版应默认开启 rdna3fa")
            self.assertTrue(
                cfg["hardware"]["profile"].startswith("rdna3_"),
                "A 卡版默认档位应为 rdna3_*：" + str(cfg["hardware"].get("profile")),
            )
        else:
            self.assertIn("NVIDIA-Infra", variant)
            self.assertNotIn("rdna3fa", cfg["generation"], "N 卡 config 不应残留 rdna3fa")
            self.assertNotIn("sla", cfg["generation"], "N 卡 config 不应残留 A 卡 SLA 块")
            self.assertEqual(cfg["hardware"]["profile"], "nvidia_infra", "N 卡版默认档位应为 nvidia_infra")
            self.assertEqual(cfg["hardware"]["backend"], "cuda", "N 卡版 backend 应为 cuda")


class TestSyntax(unittest.TestCase):
    def test_python_compiles(self):
        import py_compile

        failures = []
        with tempfile.TemporaryDirectory() as tmpdir:
            for path in ROOT.glob("*.py"):
                cfile = str(Path(tmpdir) / (path.stem + ".pyc"))
                try:
                    py_compile.compile(str(path), cfile=cfile, doraise=True)
                except py_compile.PyCompileError as exc:
                    failures.append("{0}: {1}".format(path.name, exc))
        self.assertEqual(failures, [], "编译失败：\n" + "\n".join(failures))

    def test_json_files_valid(self):
        for name in ("config.json", "shots.example.json", "integrity.json"):
            json.loads((ROOT / name).read_text(encoding="utf-8-sig"))

    def test_ps1_has_bom_and_parses(self):
        for name in ("pipeline_gui.ps1", "proc_ctl.ps1"):
            raw = (ROOT / name).read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "{0} 缺少 UTF-8 BOM".format(name))
        if os.name != "nt":
            self.skipTest("非 Windows，跳过 PowerShell 语法检查")
        for name in ("pipeline_gui.ps1", "proc_ctl.ps1"):
            target = str((ROOT / name).resolve())
            script = (
                "$ErrorActionPreference='Stop'\r\n"
                "$errs=$null\r\n"
                "$null=[System.Management.Automation.Language.Parser]::ParseFile('" + target + "',[ref]$null,[ref]$errs)\r\n"
                "if($errs.Count -gt 0){ $errs | ForEach-Object { Write-Output $_.Message }; exit 1 }\r\n"
                "exit 0\r\n"
            )
            with tempfile.NamedTemporaryFile(
                "w", suffix=".ps1", delete=False, encoding="utf-8-sig"
            ) as handle:
                handle.write(script)
                tmp = handle.name
            try:
                proc = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            finally:
                Path(tmp).unlink(missing_ok=True)
            self.assertEqual(
                proc.returncode, 0, "{0} 解析失败：\n{1}".format(name, proc.stdout + proc.stderr)
            )


class TestIntegrity(unittest.TestCase):
    def test_integrity_hashes_match(self):
        data = json.loads((ROOT / "integrity.json").read_text(encoding="utf-8-sig"))
        self.assertGreaterEqual(len(data.get("files", [])), 6)
        for entry in data["files"]:
            path = ROOT / entry["path"]
            self.assertTrue(path.is_file(), "integrity 记录的文件不存在：" + entry["path"])
            self.assertEqual(sha256_file(path), entry["sha256"], "哈希不符：" + entry["path"])

    def test_brand_guard_check(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "brand_guard.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
