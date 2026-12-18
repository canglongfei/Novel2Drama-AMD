# -*- coding: utf-8 -*-
"""D4 候选测试：hw_profile 自动分档增强（ROCm 版本探测 / 档位映射 / CLI JSON）。

运行方式（无需第三方依赖）：
  python -m unittest discover -s . -p "test_*.py" -v
  python -m unittest test_hw_profile -v

所有 ROCm 版本相关用例都通过 subprocess/环境变量 mock 注入样本文本，
不依赖真机，也不会真的去跑 GPU/ComfyUI。
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# 保证无论本文件放在候选目录、还是 Novel2Drama-AMD/tests/ 下，都能导入 hw_profile。
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))

import hw_profile  # noqa: E402


class _FakeProc:
    """模拟 subprocess.CompletedProcess 中被用到的字段。"""

    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _run_stub(hip_out="", rocm_out="", fail=False):
    """构造 subprocess.run 替身：按命令名返回预设输出或失败。"""

    def _stub(cmd, **kwargs):
        key = cmd[0] if cmd else ""
        if fail:
            return _FakeProc(1, "")
        if key == "hipconfig":
            return _FakeProc(0, hip_out)
        if key == "rocminfo":
            return _FakeProc(0, rocm_out)
        return _FakeProc(0, "")

    return _stub


def _clean_env():
    """清掉可能影响探测的 ROCm 环境变量（置空）。"""
    return mock.patch.dict(os.environ, {"HIP_PATH": "", "ROCM_PATH": ""}, clear=False)


class TestRocmVersionParsing(unittest.TestCase):
    """ROCm 版本文本解析函数。"""

    def test_parse_hipconfig_sample(self):
        self.assertEqual(
            hw_profile.parse_rocm_version_text("ROCm version: 6.2.x\n"),
            "6.2.x",
        )

    def test_parse_rocminfo_sample(self):
        self.assertEqual(
            hw_profile.parse_rocm_version_text("ROCm Version: 6.2.4\n"),
            "6.2.4",
        )

    def test_parse_plain_rocm_number(self):
        self.assertEqual(
            hw_profile.parse_rocm_version_text("AMD ROCm 6.3.0"),
            "6.3.0",
        )

    def test_parse_bare_version_file(self):
        self.assertEqual(hw_profile.parse_rocm_version_text("6.2.4\n"), "6.2.4")

    def test_parse_garbage_returns_empty(self):
        self.assertEqual(hw_profile.parse_rocm_version_text("no version here"), "")
        self.assertEqual(hw_profile.parse_rocm_version_text(""), "")


class TestDetectRocmVersion(unittest.TestCase):
    """detect_rocm_version：多级探测 + 失败兜底 + 非 Windows 不崩。"""

    def test_detect_from_hipconfig(self):
        with mock.patch.object(
            hw_profile.subprocess, "run", side_effect=_run_stub(hip_out="ROCm version: 6.2.x\n")
        ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[]), _clean_env():
            self.assertEqual(hw_profile.detect_rocm_version(), "6.2.x")

    def test_detect_falls_back_to_rocminfo(self):
        with mock.patch.object(
            hw_profile.subprocess, "run", side_effect=_run_stub(rocm_out="ROCm Version: 6.2.4\n")
        ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[]), _clean_env():
            self.assertEqual(hw_profile.detect_rocm_version(), "6.2.4")

    def test_detect_all_fail_returns_empty(self):
        with mock.patch.object(
            hw_profile.subprocess, "run", side_effect=_run_stub(fail=True)
        ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[]), _clean_env():
            self.assertEqual(hw_profile.detect_rocm_version(), "")

    def test_detect_never_raises_when_subprocess_errors(self):
        with mock.patch.object(
            hw_profile.subprocess, "run", side_effect=OSError("boom")
        ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[]), _clean_env():
            self.assertEqual(hw_profile.detect_rocm_version(), "")

    def test_detect_from_env_var_version_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "version.txt").write_text("ROCm version: 6.1.2\n", encoding="utf-8")
            env = {"HIP_PATH": tmp, "ROCM_PATH": ""}
            with mock.patch.object(
                hw_profile.subprocess, "run", side_effect=_run_stub(fail=True)
            ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[]), \
                    mock.patch.dict(os.environ, env, clear=False):
                self.assertEqual(hw_profile.detect_rocm_version(), "6.1.2")

    def test_detect_from_version_subdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "6.4.0").mkdir()
            with mock.patch.object(
                hw_profile.subprocess, "run", side_effect=_run_stub(fail=True)
            ), mock.patch.object(hw_profile, "_rocm_dir_candidates", return_value=[tmp]), \
                    _clean_env():
                self.assertEqual(hw_profile.detect_rocm_version(), "6.4.0")

    def test_detect_non_windows_does_not_crash(self):
        # 非 Windows：目录候选应为空，命令全失败时返回空串且不抛异常。
        with mock.patch.object(hw_profile, "_is_windows", return_value=False), \
                mock.patch.object(hw_profile.subprocess, "run", side_effect=_run_stub(fail=True)), \
                _clean_env():
            self.assertEqual(hw_profile._rocm_dir_candidates(), [])
            self.assertEqual(hw_profile.detect_rocm_version(), "")


class TestClassifyProfile(unittest.TestCase):
    """型号 + 显存 → 档位映射（合成输入，不触碰真机）。"""

    def test_nvidia(self):
        profile, reason = hw_profile.classify_profile(["NVIDIA GeForce RTX 4090"], 24)
        self.assertEqual(profile, "nvidia_infra")
        self.assertTrue(reason)

    def test_7900xtx_by_model(self):
        profile, _ = hw_profile.classify_profile(["AMD Radeon RX 7900 XTX"], 20)
        self.assertEqual(profile, "rdna3_high")

    def test_7900xtx_by_vram(self):
        profile, _ = hw_profile.classify_profile([], 24)
        self.assertEqual(profile, "rdna3_high")

    def test_7900xt(self):
        profile, _ = hw_profile.classify_profile(["AMD Radeon RX 7900 XT"], 20)
        self.assertEqual(profile, "rdna3_mid")

    def test_7900xt_by_vram(self):
        profile, _ = hw_profile.classify_profile([], 20)
        self.assertEqual(profile, "rdna3_mid")

    def test_7800xt(self):
        profile, _ = hw_profile.classify_profile(["AMD Radeon RX 7800 XT"], 16)
        self.assertEqual(profile, "rdna3_low")

    def test_7900gre_16g_low(self):
        # 7900 GRE 为 16G：按保守口径归低档（中档要求更高显存）
        profile, _ = hw_profile.classify_profile(["AMD Radeon RX 7900 GRE"], 16)
        self.assertEqual(profile, "rdna3_low")

    def test_7700xt_by_vram(self):
        profile, _ = hw_profile.classify_profile([], 12)
        self.assertEqual(profile, "rdna3_low")

    def test_empty_input_empty_profile(self):
        profile, reason = hw_profile.classify_profile([], 0)
        self.assertEqual(profile, "")
        self.assertTrue(reason)

    def test_unknown_model_empty_profile(self):
        profile, _ = hw_profile.classify_profile(["Some Unknown Card"], 0)
        self.assertEqual(profile, "")


class TestDetectProfileDict(unittest.TestCase):
    """detect_profile() 返回结构。"""

    def test_dict_keys_and_values(self):
        fake_names = ["AMD Radeon RX 7900 XT"]
        with mock.patch.object(hw_profile, "detect_gpu_names", return_value=fake_names), \
                mock.patch.object(hw_profile, "detect_vram_gb", return_value=20), \
                mock.patch.object(hw_profile, "detect_rocm_version", return_value="6.2.4"), \
                mock.patch.object(hw_profile, "detect_backend", return_value="rocm"):
            info = hw_profile.detect_profile()
        self.assertEqual(
            set(info.keys()),
            {"gpu_names", "vram_gb", "rocm_version", "backend", "profile", "reason"},
        )
        self.assertEqual(info["gpu_names"], fake_names)
        self.assertEqual(info["vram_gb"], 20)
        self.assertEqual(info["rocm_version"], "6.2.4")
        self.assertEqual(info["backend"], "rocm")
        self.assertEqual(info["profile"], "rdna3_mid")
        self.assertTrue(info["reason"])
        self.assertIn("6.2.4", info["reason"])

    def test_empty_detection_gives_empty_profile(self):
        with mock.patch.object(hw_profile, "detect_gpu_names", return_value=[]), \
                mock.patch.object(hw_profile, "detect_vram_gb", return_value=0), \
                mock.patch.object(hw_profile, "detect_rocm_version", return_value=""), \
                mock.patch.object(hw_profile, "detect_backend", return_value="unknown"):
            info = hw_profile.detect_profile()
        self.assertEqual(info["profile"], "")
        self.assertEqual(info["gpu_names"], [])
        self.assertEqual(info["vram_gb"], 0)

    def test_nvidia_forces_cuda_backend(self):
        with mock.patch.object(
            hw_profile, "detect_gpu_names", return_value=["NVIDIA GeForce RTX 4090"]
        ), mock.patch.object(hw_profile, "detect_vram_gb", return_value=0), \
                mock.patch.object(hw_profile, "detect_rocm_version", return_value=""), \
                mock.patch.object(hw_profile, "detect_backend", return_value="unknown"):
            info = hw_profile.detect_profile()
        self.assertEqual(info["backend"], "cuda")
        self.assertEqual(info["profile"], "nvidia_infra")


class TestCliDetect(unittest.TestCase):
    """CLI：--detect 人性化文本 与 --detect --json 机器可读输出。"""

    _FAKE = {
        "gpu_names": ["AMD Radeon RX 7900 XT"],
        "vram_gb": 20,
        "rocm_version": "6.2.4",
        "backend": "rocm",
        "profile": "rdna3_mid",
        "reason": "识别到 7900 XT 或显存 ≥20G，建议 rdna3_mid；ROCm 6.2.4",
    }

    def test_detect_json_structure(self):
        buf = io.StringIO()
        with mock.patch.object(hw_profile, "detect_profile", return_value=self._FAKE):
            with redirect_stdout(buf):
                rc = hw_profile.main(["--detect", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(
            set(data.keys()),
            {"gpu_names", "vram_gb", "rocm_version", "backend", "profile", "reason"},
        )
        self.assertEqual(data["profile"], "rdna3_mid")
        self.assertEqual(data["rocm_version"], "6.2.4")
        self.assertEqual(data["gpu_names"], ["AMD Radeon RX 7900 XT"])

    def test_detect_human_text_contains_all_fields(self):
        buf = io.StringIO()
        with mock.patch.object(hw_profile, "detect_profile", return_value=self._FAKE):
            with redirect_stdout(buf):
                rc = hw_profile.main(["--detect"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        for needle in ("GPU:", "VRAM:", "ROCm:", "建议档位", "理由"):
            self.assertIn(needle, out)
        self.assertIn("rdna3_mid", out)
        self.assertIn("6.2.4", out)

    def test_list_does_not_crash(self):
        # 候选目录内没有 profiles/，这里只验证 --list 逻辑本身不崩。
        buf = io.StringIO()
        with mock.patch.object(
            hw_profile, "list_profiles", return_value=["rdna3_mid", "rdna3_low"]
        ), mock.patch.object(
            hw_profile, "load_profile", side_effect=lambda n: {"name": n, "description": "测试档位"}
        ), redirect_stdout(buf):
            rc = hw_profile.main(["--list"])
        self.assertEqual(rc, 0)
        self.assertIn("rdna3_mid", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
