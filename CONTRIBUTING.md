# 参与贡献

感谢关注 Novel2Drama。提交 Issue / PR 前请先看下面几条。

## 开发环境

- Windows 10/11 + PowerShell 5.1（GUI/启动器只支持 Windows）
- Python 3.10+；运行主流程还需要 ComfyUI（含对应模型）与 ffmpeg
- **跑测试不需要 GPU、不需要 ComfyUI、不需要联网**

## 本地自检

```powershell
python -m unittest discover -s tests -v
```

测试覆盖：结构/脱敏/JSON/编译/PS1 语法/BOM/品牌/integrity/硬件档位/mock ComfyUI + `run_batch.py` 无 GPU 端到端。

## Issue

- Bug：用 `Bug report` 模板，附日志（先删掉本机路径与凭据）
- 兼容性反馈：用 `Compatibility report` 模板，写清 GPU 型号、显存、ROCm/ComfyUI 版本、使用的 profile
- 未实机验证的型号请不要写成“已验证/性能承诺”

## PR 规则

- 一个 PR 只做一件事，说明动机与影响面
- 不提交：真实凭据、个人绝对路径、模型权重、`refs/` 个人图片、日志、生成视频、`__pycache__`
- 硬件相关结论标 `[已验证]` / `[未实机验证]`
- 改动 `config.json`/`profiles/` 时同步文档；最后跑一遍本地测试

## 安全

见 [SECURITY.md](SECURITY.md)。不要在公开 Issue 里贴真实 API Key。
