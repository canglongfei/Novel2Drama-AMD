# config.json 配置参考（Novel2Drama · A 卡版）

> 适用版本：v2.0.0（开源基线）。本文以仓库根目录 `config.json` **实际存在的键**为准，逐项列出「键 / 默认值 / 说明 / 是否必改」，不新增、不虚构任何配置键。
> `config.json` 是**占位符模板**：讯飞凭据为 `YOUR_*` 占位，默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 布局书写，**请按本机安装目录修改**。
> 脚本以 `utf-8-sig` 读取该文件，带 BOM 也能正常解析。

「是否必改」取值含义：

- **是**：默认值只适用于示例布局，实际运行前必须改成本机值；
- **按需**：默认值可用，仅在特定环境或目标下需要调整；
- **否**：一般无需改动。

---

## 1. 顶层连接与路径

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `comfy_url` | `http://127.0.0.1:8188` | ComfyUI 的 HTTP 端点，脚本通过 `/prompt`、`/history`、`/interrupt` 等接口提交与取回。仅本机回环，不要暴露到公网 | 按需（端口变化时改） |
| `comfy_root` | `C:/ComfyUI/ai/ComfyUI` | ComfyUI 安装目录。**示例布局，需指向本机实际安装目录** | **是** |
| `character_ref` | `refs/hero.png` | 默认角色参考图路径，批量生成时会自动复制到 `ComfyUI\input\` 并接给 `ref_images` | **是**（换主角或路径不同时改） |

## 2. `models.*`

模型权重**不随仓库分发**，需自行下载并放到本机对应目录。以下均为**文件名**，脚本按 ComfyUI 的模型目录约定解析。

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `models.diffusion` | `MiniMax-H3-Ref2VA-int8_convrot.safetensors` | H3 主模型（int8 量化），视频生成主干 | 按需（文件名不同时改） |
| `models.clip` | `qwen3-vl-32b-int8_convrot.safetensors` | 32B 量化 CLIP，文本/参考图编码 | 按需 |
| `models.video_vae` | `MiniMax-H3-video_vae.safetensors` | 视频 VAE，用于解码画面 | 按需 |
| `models.audio_vae` | `MiniMax-H3-audio_vae.safetensors` | 音频 VAE，用于解码音频 | 按需 |
| `models.lora` | `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` | 4 步 turbo LoRA | 按需 |
| `models.checkpoint_2d` | `realvisxlV50_v50LightningBakedvae_full_fp16.safetensors` | 参考图（2D 静帧）生成所用 checkpoint | 按需 |

> 模型许可由用户自行确认，本项目不分发、不担保模型权重。详见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。

## 3. `generation.*`

### 3.1 主参数

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `generation.width` | `768` | 生成画面宽（像素）。7900 XT 实测值 | 按需 |
| `generation.height` | `512` | 生成画面高（像素）。7900 XT 实测值 | 按需 |
| `generation.steps` | `4` | 采样步数，配合 4 步 turbo LoRA。调高（如 6/8）更稳但更慢 | 否 |
| `generation.cfg` | `1.0` | CFG 引导强度 | 否 |
| `generation.sampler` | `euler` | 采样器 | 否 |
| `generation.scheduler` | `simple` | 调度器 | 否 |
| `generation.fps` | `24` | 输出帧率 | 按需 |
| `generation.lora_strength` | `1.0` | LoRA 强度，0.85 时人脸更稳但风格略变 | 按需 |
| `generation.ref_image_size` | `match` | 参考图尺寸处理方式 | 否 |
| `generation.face_guard` | `true` | 人脸保护：把漏网的宽景别改写成中近景并补对焦要求；可用 `--no-face-guard` 关闭 | 否 |
| `generation.rdna3fa` | `true` | 开启 RDNA3 FlashAttention（A 卡专属，gfx1100）；节点未注册会自动关闭并告警 | 按需（非 gfx1100 环境建议关） |

### 3.2 `generation.sla`（稀疏注意力加速块，A 卡 / ROCm 专属）

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `generation.sla.enabled` | `false` | 是否开启 SLA 稀疏加速。`rdna3_high` 档会置为 `true`；节点未注册会自动关闭并告警 | 否 |
| `generation.sla.sparsity_ratio` | `0.85` | 稀疏比例 | 否 |
| `generation.sla.block_size` | `"64"` | 稀疏分块大小 | 否 |
| `generation.sla.min_seq_len` | `8192` | 触发稀疏的最小序列长度 | 否 |
| `generation.sla.dense_last_steps` | `0` | 末尾保留的稠密步数 | 否 |
| `generation.sla.dense_backend` | `"auto"` | 稠密后端选择 | 否 |

## 4. `hardware.*`

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `hardware.profile` | `rdna3_mid` | 默认硬件档位：`rdna3_high` / `rdna3_mid` / `rdna3_low` / `nvidia_infra` | 按需（建议先用 `hw_profile.py --detect` 确认） |
| `hardware.backend` | `rocm` | 计算后端：`rocm` / `cuda`。N 卡档为 `cuda` | 否 |
| `hardware.max_batch_5s` | `2` | 5 秒及更长镜头每批上限，防止显存 OOM | 否 |
| `hardware.max_batch_short` | `5` | 短于 4.5 秒镜头每批上限 | 否 |
| `hardware.max_frames_warn` | `180` | 单镜头帧数告警阈值（约 6 秒） | 否 |

> 低显存档（`rdna3_low`）会把批次改为 1 / 2，帧数告警阈值降为 120。

## 5. `paths.*`

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `paths.refs` | `refs` | 参考图目录（相对流水线目录） | **是**（目录不同时改） |
| `paths.output` | `../ComfyUI/output/novel` | 成片输出根目录，镜头输出到 `output\novel\<project>\` | **是**（输出位置不同时改） |
| `paths.logs` | `logs` | 批处理日志目录，日志名形如 `run_<project>_<时间>.log` | 按需 |

## 6. `llm.*`（本地大模型，用于小说拆分镜）

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `llm.endpoints` | `["http://127.0.0.1:1234/v1", "http://127.0.0.1:11434/v1"]` | 依次尝试的本地 LLM 端点：LM Studio（1234）与 Ollama（11434），仅本机回环 | 按需（端点/端口不同时改） |
| `llm.model` | `""` | 模型名，留空表示使用端点默认模型 | 按需 |
| `llm.temperature` | `0.4` | 采样温度 | 否 |
| `llm.max_chars_per_call` | `6000` | 单次调用允许的小说字数，越小越不容易被截断 | 按需 |
| `llm.max_tokens` | `16384` | 单次输出 token 上限；被截断会自动翻倍重试并拆半 | 按需（受本机显存与上下文约束） |

## 7. `tts.*`（配音）

### 7.1 主参数

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `tts.engine` | `edge` | 配音引擎：`edge`（默认，需自行 `pip install edge-tts`）或 `xfyun`（讯飞，需填凭据） | 按需 |
| `tts.voice` | `aisjinger` | 默认台词音色（讯飞 vcn 或 edge voice id） | 按需 |
| `tts.narrator_voice` | `aisjiuxu` | 旁白音色 | 按需 |
| `tts.female_voice` | `aisjinger` | 女主台词音色（双主角时用） | 按需 |
| `tts.bg_volume` | `0.3` | 背景音乐音量（30%） | 否 |
| `tts.tts_volume` | `1.0` | 人声音量 | 否 |
| `tts.loudnorm` | `-16` | 响度归一目标 LUFS；设为 `0` 关闭 | 否 |
| `tts.sharpen` | `true` | 成片锐化开关 | 否 |
| `tts.unsharp` | `"5:5:0.5:5:5:0.0"` | 锐化参数（ffmpeg unsharp） | 否 |
| `tts.max_atempo` | `1.35` | 语速微加速上限，避免机器味 | 否 |
| `tts.gap_sentence` | `0.18` | 句内逗号级切分后的停顿（秒） | 否 |
| `tts.gap_period` | `0.26` | `。！？` 之后的停顿（秒） | 否 |
| `tts.pause_ellipsis` | `0.45` | `……` 之后的停顿（秒） | 否 |
| `tts.pause_dash` | `0.35` | `——` 之后的停顿（秒） | 否 |
| `tts.gap_lead` | `0.15` | 每个镜头开头的留白（秒） | 否 |
| `tts.female_names` | `["女主", "女配"]` | 识别女性角色名的关键词，用于挑选女主音色 | 否 |

### 7.2 `tts.xfyun`（讯飞 TTS）

> **开源基线版已清空讯飞凭据为占位符，需自行填写。** 也可改用环境变量 `XFYUN_APP_ID` / `XFYUN_API_KEY` / `XFYUN_API_SECRET` 提供，不必写进文件。

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `tts.xfyun.app_id` | `"YOUR_APP_ID_HERE"` | 讯飞应用 ID，**占位符，需自己填** | **是**（使用讯飞时） |
| `tts.xfyun.api_key` | `"YOUR_API_KEY_HERE"` | 讯飞 API Key，**占位符，需自己填** | **是**（使用讯飞时） |
| `tts.xfyun.api_secret` | `"YOUR_API_SECRET_HERE"` | 讯飞 API Secret，**占位符，需自己填** | **是**（使用讯飞时） |
| `tts.xfyun.api` | `v2` | `v2` = 在线流式语音合成（16kHz，2019 年那批音色）；`super` = 超拟人（24kHz），需在讯飞控制台单独开通，未开通返回 `11200 licc limit` | 按需 |
| `tts.xfyun.speed` | `50` | 语速（讯飞 0~100） | 否 |
| `tts.xfyun.narrator_speed` | `46` | 旁白语速 | 否 |
| `tts.xfyun.volume` | `52` | 音量 | 否 |
| `tts.xfyun.pitch` | `50` | 音高 | 否 |
| `tts.xfyun.jitter` | `0.3` | 按文本哈希对语速/音高/音量做微抖动，避免逐句一个腔调；设为 `0` 关闭 | 否 |

> **已移除的键**：`tts.xfyun.api_password` 已不在当前模板中（代码只读取 `app_id` / `api_key` / `api_secret`），不要手工补回。

### 7.3 `tts.edge`（Edge-TTS）

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `tts.edge.voice` | `zh-CN-XiaoxiaoNeural` | 默认台词音色 | 否 |
| `tts.edge.narrator_voice` | `zh-CN-YunjianNeural` | 旁白音色 | 否 |
| `tts.edge.female_voice` | `zh-CN-XiaoxiaoNeural` | 女主台词音色 | 否 |
| `tts.edge.narrator_rate` | `+0%` | 旁白语速偏移 | 否 |

> Edge-TTS 为在线服务，需自行确认其服务条款；离线环境请预先装好依赖，脚本不会静默联网。

## 8. `guard.*`（温度与超时保护）

| 键 | 默认值 | 说明 | 是否必改 |
|---|---|---|---|
| `guard.enabled` | `false` | 批处理温度等待总开关；开启后每个镜头开始前检查 GPU 温度 | 按需（默认关闭，用 `--no-guard` 可临时关闭） |
| `guard.probe` | `""` | 温度探针可执行文件路径，留空则按默认位置查找（示例布局下为 `TempGuard\lib\TempProbe.exe`） | 按需 |
| `guard.pause_temp` | `88` | 达到该温度（°C）暂停排队 | 否 |
| `guard.resume_temp` | `75` | 降到该温度（°C）后继续 | 否 |
| `guard.shot_timeout_sec` | `1500` | 单镜头超时秒数，超时自动 `/interrupt` 并重试一次 | 否 |
| `guard.poll_sec` | `5` | 轮询间隔（秒） | 否 |
| `guard.min_free_gb` | `20` | 可用显存（GB）下限告警阈值 | 按需 |

> 温度读不到（如非管理员）时，日志会提示后继续，不会卡住。整机级过热保护由 `TempGuard` 计划任务另行提供。

---

## 最小改动清单

只做必要修改即可跑通，其他键保持默认即可。以下为**按优先级排序的最小改动**：

| # | 改动项 | 改什么 | 为什么必改 |
|---|---|---|---|
| 1 | `comfy_root` | 改为本机 ComfyUI 实际安装目录 | 默认值是示例布局 |
| 2 | `paths.refs` / `paths.output` / `paths.logs` | 改为本机实际目录 | 决定参考图与成片读写位置 |
| 3 | `character_ref` | 指向本机参考图 | 决定默认角色 |
| 4 | `comfy_url` / `llm.endpoints` | 端口与本机端点不一致时同步 | 连不上 ComfyUI / 本地 LLM |
| 5 | `hardware.profile` | 按显卡确认档位（可用 `hw_profile.py --detect`） | 决定批次保护与 FA/SLA |
| 6 | `tts.xfyun.*` 凭据 | 使用讯飞时填入 `app_id` / `api_key` / `api_secret` | 占位符无法调用 |
| 7 | `tts.engine` | 想用讯飞就改为 `xfyun`，或保持 `edge` 并 `pip install edge-tts` | 决定配音引擎 |

> 只做第 1~4 项即可跑通批量生成；第 5~7 项按是否需要本地 LLM / 讯飞配音决定。

## 档位与配置优先级

**档位选择方式**（从低到高）：

1. **`config.json` 默认值** —— 顶层配置中的默认项；
2. **档位文件**（`profiles/<name>.json`）—— 通过 `config.json → hardware.profile`、GUI「硬件档位」下拉，或 `run_batch.py --profile <name>` 选中；档位会合并进 `generation`（FA/SLA、分辨率、步数、LoRA）与 `hardware`（backend、批次上限、帧数阈值）；
3. **命令行参数** —— 优先级最高，在档位合并**之后**覆盖。

**优先级总规则：命令行 > 档位 > `config.json` 默认值。**

| 层级 | 来源 | 影响范围 |
|---|---|---|
| 命令行 | `--profile`、`--width`、`--height`、`--steps`、`--lora`、`--sla`、`--rdna3fa`、`--no-guard`、`--no-face-guard` 等 | 临时覆盖，只影响本次运行 |
| 档位文件 | `profiles/rdna3_high.json` 等 | FA/SLA、分辨率、步数、批次上限、帧数告警 |
| 配置文件 | `config.json` 各键 | 默认值，长期生效 |

**档位速览：**

| 档位 | 适用 | FA | SLA | 批次上限（5s / 短镜） | 状态 |
|---|---|---|---|---|---|
| `rdna3_high` | 7900 XTX 24G | 开 | 开 | 2 / 5 | **未实机验证**（SLA 需节点存在） |
| `rdna3_mid` | 7900 XT 20G | 开 | 关 | 2 / 5 | 7900 XT 20G **已验证**（FA） |
| `rdna3_low` | 7900 GRE 16G / 7800 XT / 7700 XT / 7600 等 ≤16G | 关 | 关 | 1 / 2 | **未实机验证**，只做安全降级 |
| `nvidia_infra` | NVIDIA 基础设施 | 关 | 关 | 2 / 5 | **未做性能测试** |

**节点安全降级**：FA 与 SLA 节点若未注册，脚本会自动关闭对应加速并告警，避免提交未知节点导致失败；未实测型号不据此承诺性能。

---

## 附：已移除 / 不再使用的键

以下键**不在当前 `config.json` 模板中**，不要自行补回，否则属于无效配置：

| 键 | 状态 | 说明 |
|---|---|---|
| `tts.xfyun.api_password` | **已移除** | 代码只读取 `app_id` / `api_key` / `api_secret`，此键无读取方 |
| `tts.duck` | 不存在 | 闪避混音由命令行 `--no-duck` 控制，不由该键驱动 |
| `tts.edge.rate` | 不存在 | 代码只读取 `tts.edge.narrator_rate` |

> 配置中的键如与本文不一致，以仓库根目录实际 `config.json` 为准；本文不包含任何模板中不存在的键。
