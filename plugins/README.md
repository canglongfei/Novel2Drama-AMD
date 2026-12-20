# 插件基座（v2.0.8 预览）

本目录只放**插件契约**和**示例插件**；核心 MIT 代码不合并第三方实现。

## 契约

每个插件一个目录，含 `plugin.json` 与入口 `.py`：

```json
{
  "name": "example_logger",
  "version": "0.1.0",
  "api_version": 1,
  "entry": "plugin.py",
  "license": "MIT",
  "description": "示例：加载时打印一行日志"
}
```

入口必须提供 `register(api)`，可注册 hook：

`on_load` / `on_batch_start` / `on_shot_done` / `on_batch_end` / `on_error`

```python
def register(api):
    api.register_hook("on_load", lambda payload: api.log("loaded"))
```

## 安全

- 插件是**本地可执行代码**，默认不加载；需在 `config.json -> plugins.enabled` 显式启用（或 CLI `--enabled`）。
- manifest 必须声明 `license`；无 license 的插件会被拒绝。
- 首次加载前请自行审阅插件源码；不要加载来源不明的插件。

## 命令

```powershell
python plugin_loader.py list
python plugin_loader.py validate
python plugin_loader.py run-hook on_load --enabled example_logger
```

## 路线

v2.0.8 插件基座（发现/校验/加载/hook）→ v2.1.x 插件模板与示例库 → v3 生态。
