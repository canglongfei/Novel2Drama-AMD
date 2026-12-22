# Novel2Drama-AMD v2.0

[![CI](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml/badge.svg?branch=v2.0)](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml)

> 基于 ComfyUI + MiniMax H3 的「小说 → 短剧」全自动流水线（AMD RDNA3 优化版）。
> 完整中文文档见 [README_zh.md](README_zh.md)；配置参考见 [docs/configuration.md](docs/configuration.md)；
> 常见问题见 [docs/faq.md](docs/faq.md)；英文文档见 [docs/README.en.md](docs/README.en.md)。

## 在线展示

- 提示词速查卡 / 作品画廊 / RAG 问答：<https://novel2drama-amd-prompts.pages.dev>
- 展示站当前基于 v2.0.0 内容，v2.0.1 更新中；版本与资产以 GitHub Release 为准。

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
| `doctor.py` | 一键环境自检（Python/配置/端口/ffmpeg/磁盘/档位，离线） |
| `plugin_loader.py` / `plugins/` | 插件基座与示例（manifest 校验 + hook，默认不加载） |
| `config_check.py` | config.json 结构/类型/枚举/路径体检（离线） |
| `tests/` | 离线自检（78 项，无需 GPU） |
| `docs/` | FAQ、配置参考、兼容矩阵、发布说明、英文 README、许可说明 |
| `THIRD_PARTY_LICENSES.md` | 第三方组件与许可 |
<img width="1873" height="1809" alt="524c98db-5953-4997-a03f-98d598b6df90" src="https://github.com/user-attachments/assets/cd129b7a-bf01-46cf-a26f-76785dbead9b" />

## 安全提示

只监听本机回环端口（ComfyUI 8188 / LM Studio 1234 / Ollama 11434），不要暴露公网；开源版不会在运行时自动联网安装依赖。

## License & credits

MIT（见 [LICENSE](LICENSE)），仅覆盖本项目代码，不覆盖第三方组件与模型权重。
作者：B站：弑神者十香 ｜ GitHub：canglongfei（https://github.com/canglongfei/Novel2Drama-AMD）

- ModelScope 模型页（模型名不变，文件/版本随 GitHub 同步）：https://modelscope.cn/models/canglongfei/Novel2Drama-AMD
- HuggingFace 镜像：https://huggingface.co/kingcanglong/Novel2Drama-AMD （N 卡：https://huggingface.co/kingcanglong/Novel2Drama-NVIDIA-Infra）

## v2.0.0 功能与体验升级

本次除了脱敏、测试 harness 与硬件分档，还补齐了几项实际使用体验：

1. **界面与缩放适配**
   - GUI 布局适配不同系统缩放与分辨率，减少高分屏/缩放比例异常时的控件错位。
   - 温控守护状态移到界面中间可视区域，运行时可直接查看温控/守护状态，不必翻日志。

2. **本地 LLM 服务联动**
   - 支持 LM Studio（1234）与 Ollama（11434）端点检测与启动入口，`llm.endpoints` 可自动探测。
   - 减少手动切换本地模型服务的步骤；模型名可留空，由本地服务当前加载模型决定。

3. **长篇小说文本切分**
   - 新增 `split_novel.py`，按 `llm.max_chars_per_call`（默认 6000 字）分段拆解，再合并生成 `shots.json`。
   - 用于避免大长篇单次调用超时、JSON 截断或卡死；长篇可按章节/分段处理。

4. **温控守护说明**
   - TempGuard 状态已可视化，但默认 `guard.enabled=false`、`probe` 为空。
   - 需要用户按本机环境配置探测程序路径并开启后才会生效；未配置时不会自动测温。

5. **硬件分档与降级**
   - `rdna3_high / rdna3_mid / rdna3_low / nvidia_infra` 四档；
   - 7900XT 20G 深度实测；其他 RDNA3 7000 系与 RDNA2 未实机验证；
   - FA/SLA 节点未注册时自动关闭并告警；
   - NVIDIA 版为独立仓库通用基础设施版，不含 AMD 专属加速，不承诺性能。

> 以上功能升级不改变验证边界：只对 7900 XT 20G 做深度实测；其余型号为分档兼容/未实机验证，不构成性能承诺。
> ### 界面升级截图说明
- **界面缩放**：顶部提供缩放选项，适配不同分辨率/系统缩放，减少控件错位。
- **温控可视**：温度监护条移到界面中部，显示 ComfyUI 状态、CPU/GPU/热点温度与阈值；需先配置 `guard.probe` 并启用 `guard.enabled`，未配置时不会自动测温。
- **长文切分**：新增“切割文章...”入口，长篇先切块再转 JSON，避免单次输入过大导致超时/截断/卡死。
- **本地 LLM 入口**：界面提供“启动 LM/Ollama”按钮及 LM Studio/Ollama 下拉，配合 `llm.endpoints` 检测本机 1234/11434 服务。
- **多参考图**：支持多张角色参考图导入，便于固定女主/男主形象。

## 反馈与贡献

- 参与贡献：[CONTRIBUTING.md](CONTRIBUTING.md)
- 安全问题：[SECURITY.md](SECURITY.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)
- 发布包校验：[docs/verification.md](docs/verification.md)
