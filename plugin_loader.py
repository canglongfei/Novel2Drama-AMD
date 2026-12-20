#!/usr/bin/env python3
"""plugin_loader.py — 轻量插件基座（v2.0.8 预览）。

设计原则（clean-room）：
- 核心 MIT 代码不合并第三方实现；插件是独立目录、独立许可。
- 插件必须显式启用（config.json -> plugins.enabled），默认不加载。
- 插件 manifest 必须声明 api_version / entry / license；缺失即拒绝。
- 本模块只提供发现、校验、加载与 hook 分发；不内置任何第三方代码。

CLI:
    python plugin_loader.py list
    python plugin_loader.py validate
    python plugin_loader.py run-hook on_load --enabled example_logger
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

PLUGIN_API_VERSION = 1
PLUGIN_ROOT = Path(__file__).resolve().parent / "plugins"
NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
REQUIRED = ("name", "version", "api_version", "entry", "license", "description")
HOOKS = ("on_load", "on_batch_start", "on_shot_done", "on_batch_end", "on_error")


@dataclass
class Plugin:
    name: str
    version: str
    api_version: int
    entry: Path
    license: str
    description: str
    root: Path
    manifest: dict = field(default_factory=dict)


class PluginAPI:
    """传给插件 register(api) 的稳定接口。"""

    def __init__(self, plugin: Plugin):
        self.plugin = plugin
        self.hooks: dict[str, list[Callable[..., Any]]] = {h: [] for h in HOOKS}
        self.logs: list[str] = []

    def register_hook(self, name: str, fn: Callable[..., Any]) -> None:
        if name not in HOOKS:
            raise ValueError(f"未知 hook: {name}（可用：{', '.join(HOOKS)}）")
        if not callable(fn):
            raise TypeError("hook 必须是可调用对象")
        self.hooks[name].append(fn)

    def log(self, message: str) -> None:
        self.logs.append(str(message))


def validate_manifest(data: Any, root: Path) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["manifest 必须是 JSON 对象"]
    for key in REQUIRED:
        if key not in data:
            errors.append(f"缺少字段：{key}")
    if errors:
        return errors
    name = str(data["name"])
    if not NAME_RE.match(name):
        errors.append("name 只能包含字母/数字/._-，且长度 1~64")
    if not isinstance(data["api_version"], int):
        errors.append("api_version 必须是整数")
    elif data["api_version"] != PLUGIN_API_VERSION:
        errors.append(f"api_version 不兼容：{data['api_version']}（当前 {PLUGIN_API_VERSION}）")
    entry = root / str(data["entry"])
    if entry.suffix != ".py":
        errors.append("entry 必须是 .py 文件")
    if not entry.is_file():
        errors.append(f"entry 不存在：{entry}")
    if not str(data["license"]).strip():
        errors.append("license 不能为空")
    return errors


def discover(root: Path = PLUGIN_ROOT) -> tuple[list[Plugin], list[str]]:
    plugins: list[Plugin] = []
    errors: list[str] = []
    if not root.is_dir():
        return plugins, [f"插件目录不存在：{root}"]
    for manifest_path in sorted(root.glob("*/plugin.json")):
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{manifest_path}: JSON 解析失败：{exc}")
            continue
        root_dir = manifest_path.parent
        errs = validate_manifest(data, root_dir)
        if errs:
            errors.append(f"{manifest_path}: " + "; ".join(errs))
            continue
        plugins.append(Plugin(
            name=data["name"], version=str(data["version"]),
            api_version=int(data["api_version"]),
            entry=root_dir / data["entry"], license=str(data["license"]),
            description=str(data["description"]), root=root_dir, manifest=data,
        ))
    return plugins, errors


def load_plugin(plugin: Plugin) -> PluginAPI:
    spec = importlib.util.spec_from_file_location(
        f"n2d_plugin_{plugin.name.replace('.', '_')}", plugin.entry)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载插件模块：{plugin.entry}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    register = getattr(module, "register", None)
    if not callable(register):
        raise RuntimeError(f"插件 {plugin.name} 缺少 register(api) 函数")
    api = PluginAPI(plugin)
    register(api)
    return api


def load_plugins(root: Path = PLUGIN_ROOT, enabled: list[str] | None = None
                 ) -> tuple[dict[str, PluginAPI], list[str], list[str]]:
    plugins, errors = discover(root)
    loaded: dict[str, PluginAPI] = {}
    for p in plugins:
        if enabled is not None and p.name not in enabled:
            continue
        try:
            loaded[p.name] = load_plugin(p)
        except Exception as exc:  # noqa: BLE001 - 插件失败不影响主流程
            errors.append(f"{p.name}: 加载失败：{exc}")
    return loaded, errors, [p.name for p in plugins]


def run_hook(loaded: dict[str, PluginAPI], hook: str, payload: Any = None) -> list[str]:
    if hook not in HOOKS:
        raise ValueError(f"未知 hook：{hook}")
    logs: list[str] = []
    for name, api in loaded.items():
        for fn in api.hooks[hook]:
            try:
                result = fn(payload)
                if result is not None:
                    logs.append(f"{name}.{hook}: {result}")
            except Exception as exc:  # noqa: BLE001
                logs.append(f"{name}.{hook} 失败：{exc}")
    return logs


def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Novel2Drama 插件基座（预览）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("--root", default=str(PLUGIN_ROOT))
    p_val = sub.add_parser("validate")
    p_val.add_argument("--root", default=str(PLUGIN_ROOT))
    p_run = sub.add_parser("run-hook")
    p_run.add_argument("hook", choices=HOOKS)
    p_run.add_argument("--enabled", nargs="*", default=None)
    args = ap.parse_args(argv)

    if args.cmd == "list":
        plugins, errors = discover(Path(args.root))
        for p in plugins:
            print(f"{p.name} {p.version} api={p.api_version} license={p.license} - {p.description}")
        for e in errors:
            print("[ERROR]", e, file=sys.stderr)
        return 0 if not errors else 1
    if args.cmd == "validate":
        _, errors, _ = load_plugins(Path(args.root), enabled=None)
        for e in errors:
            print("[ERROR]", e)
        print(f"OK: {len(errors)} 个错误")
        return 0 if not errors else 1
    loaded, errors, _ = load_plugins(enabled=args.enabled)
    for e in errors:
        print("[ERROR]", e, file=sys.stderr)
    print("\n".join(run_hook(loaded, args.hook)) or "(无输出)")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(_main())
