# Novel2Drama-AMD v2.0

[![CI](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml/badge.svg?branch=v2.0)](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml)

> 基于 ComfyUI + MiniMax H3 的「小说 → 短剧」全自动流水线（AMD RDNA3 优化版）。
> 完整中文文档见 [README_zh.md](README_zh.md)；配置参考见 [docs/configuration.md](docs/configuration.md)；
> 常见问题见 [docs/faq.md](docs/faq.md)；英文文档见 [docs/README.en.md](docs/README.en.md)。

## 这条流水线做什么

小说 txt → 本地大模型拆成分镜 `shots.json` → ComfyUI 逐镜头生成视频 → 拼接 + 字幕（可选 TTS 配音、烧字幕、超分）→ 成片。
三步都能在 GUI 里点完，也能用命令行脚本驱动。

## 快速开始

1. 把本目录放到 ComfyUI 便携版布局：`C:\ComfyUI\ai\pipeline`（或按你的安装目录修改 `config.json`）。
2. 编辑 `config.json`：`comfy_root`、`paths`、`llm.endpoints`；TTS 凭据为 `YOUR_*` 占位符，可改用免费 Edge-TTS。
3. 模型权重**不随仓库分发**，请按 `config.json` 里的文件名自行下载放到 ComfyUI 对应目录。
4. 双击 `启动流水线_V2.bat` → 选 `[1]` 打开图形界面；或双击 `启动流水线.bat` 用三步启动器。

## 硬件与范围

- **深度实测只有一款：AMD RX 7900 XT 20G（gfx1100）**。其他 7000 系（7900XTX/GRE、7800XT、7700XT、7600 等）为分档兼容，**未完全验证**，不承诺性能。
- 硬件档位：`rdna3_high / rdna3_mid / rdna3_low / nvidia_infra`，可选 `config.json → hardware.profile`、GUI 下拉或 `run_batch.py --profile`。详见 [docs/compatibility.md](docs/compatibility.md)。
- **首次运行建议先跑 `python hw_profile.py --detect` 查看建议档位，或在 GUI「硬件档位」里手动选择**；自动识别只是保守匹配，不保证命中。
- N 卡版只保基础设施（通用 ComfyUI 调用），不含 AMD 专属加速，不做性能承诺。
- N 卡版独立仓库：[Novel2Drama-NVIDIA-Infra](https://github.com/canglongfei/Novel2Drama-NVIDIA-Infra)（仅基础设施）。
- FA（RDNA3 FlashAttention）/ SLA 节点未注册时会自动关闭并告警。

## 目录

| 路径 | 说明 |
|---|---|
| `pipeline_gui.ps1` | 图形界面（PowerShell 5.1） |
| `run_batch.py` | 批量镜头生成 |
| `text_to_json.py` / `split_novel.py` | 小说拆分镜 / 长文切分 |
| `assemble.py` | 拼接 + 字幕 + 配音 |
| `hw_profile.py` / `profiles/` | 硬件档位工具与档位定义 |
| `tests/` | 离线自检（54 项，无需 GPU） |
| `docs/` | FAQ、配置参考、兼容矩阵、发布说明、英文 README |
| `THIRD_PARTY_LICENSES.md` | 第三方组件与许可 |

## 安全提示

只监听本机回环端口（ComfyUI 8188 / LM Studio 1234 / Ollama 11434），不要暴露公网；开源版不会在运行时自动联网安装依赖。

## License & credits

MIT（见 [LICENSE](LICENSE)），仅覆盖本项目代码，不覆盖第三方组件与模型权重。
作者：B站：弑神者十香 ｜ GitHub：canglongfei（https://github.com/canglongfei/Novel2Drama-AMD）

## 反馈与贡献

- 参与贡献：[CONTRIBUTING.md](CONTRIBUTING.md)
- 安全问题：[SECURITY.md](SECURITY.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)
- 发布包校验：[docs/verification.md](docs/verification.md)
