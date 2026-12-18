# Novel2Drama-AMD v2.0 — 小说转短剧流水线（MiniMax H3 / 20G 显存）

[![CI](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml/badge.svg?branch=v2.0)](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml)

> 仓库：`Novel2Drama-AMD` ｜ https://github.com/canglongfei/Novel2Drama-AMD

> **开源基线版（2026-12-17 冻结）**：讯飞凭据已清空为占位符；默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 布局书写，请按本机安装目录修改。仅在 AMD RX 7900XT 20G（gfx1100）上深度实测，其他 7000 系为分档兼容、未完全验证。

本文是「A 卡（AMD RDNA3 优化版）」的中文说明，用于替换仓库根目录的 `README_zh.md`。配置项的逐项说明见同目录的 [`configuration.md`](configuration.md)。

## 项目简介

Novel2Drama 是一套基于 **ComfyUI + MiniMax H3** 的「小说 → 短剧」生成流水线。整条链路分三步：

1. **准备角色参考图**：从照片导入，或按人物描述用本地模型生成；
2. **批量生成镜头**：本地大模型把小说拆成 `shots.json` 分镜，脚本逐镜头提交给 ComfyUI 生成视频；
3. **拼接成片**：拼接镜头、生成字幕，可选自动配音、烧录字幕、锐化与超分。

本版本为 **AMD RDNA3 优化版**，包含 RDNA3 FlashAttention（FA）与 SLA 稀疏加速等 A 卡专属能力。全流程既可用 GUI 三步完成，也可用命令行脚本驱动。模型权重不随仓库分发，需自行下载。

## 效果与范围

**本仓库的深度实测只覆盖一款硬件：AMD RX 7900 XT 20G（gfx1100）。**

- 实测指标：单个约 5 秒镜头耗时约 **2.5~3 分钟**，分辨率 **768×512**，4 步采样，显存占用约 **18.3~18.6GB**，剩余 2~3GB。
- 已跑通的示例输出：`C:\ComfyUI\ai\ComfyUI\output\novel\demo_novel\shot_001.mp4`，人物脸与衣服与参考图 `refs\hero.png` 保持一致。

除此之外的型号一律标注 **「未实机验证」**，包括 7900 XTX、7900 GRE、7800 XT、7700 XT、7600 系列、RDNA2 型号以及所有 NVIDIA 显卡。**这些型号只提供分档兼容或基础设施能力，不承诺性能、稳定性或帧率。** 本文及配套文档中的所有非 7900 XT 结论，均不得当作性能保证。

## 快速开始

### 1. 启动器：双击 `启动流水线.bat`

这是最省事的入口。双击后会打开一个小窗口，三个按钮对应三步：

1. **导入已有照片 / 按描述生成参考图**
2. **选择 `shots.json` → 开始批量生成视频**
3. **拼接成片并生成字幕**

窗口内显示实时日志，跑完会自动打开输出目录，不需要敲命令。

启动器会自动做以下事：

- 点「生成参考图」或「开始批量生成」时，若 ComfyUI 未启动，会自动启动并等待就绪；
- `shots.json` 不存在时，自动从示例 `shots.example.json` 复制一份；
- 每个镜头开始前检查 GPU 温度（≥88°C 暂停，≤75°C 继续）；
- 失败自动重试一次，超时自动中断；
- 已生成的镜头自动跳过，中断后可接着跑。

也可以单独双击以下入口：

| 入口 | 作用 |
|---|---|
| `0_启动ComfyUI.bat` | 只启动 ComfyUI |
| `1_生成参考图.bat` | 把照片拖到它上面 = 直接导入；不带照片双击 = 打开图形界面 |
| `2_批量生成视频.bat` | 默认读 `shots.json`；也可把 `shots.json` 拖到它上面 |
| `3_拼接字幕.bat` | 默认读 `shots.json`；也可拖入 |

### 2. 图形界面（GUI）

启动器调用的是 `pipeline_gui.ps1`，界面分四个区：

| 区域 | 内容 | 主要按钮 / 选项 |
|---|---|---|
| ① 角色参考图 | 准备主角参考图（可导入多张，如女主 + 男主） | **导入已有照片…（可多选）**、**按描述生成参考图** |
| ② 导入小说转脚本 | 把小说转成 `shots.json` | **切割文章…（先切长文）**、**导入小说文本…**、**一键转JSON**、**启动 LM/Ollama** |
| ③ 批量生成视频 | 读取 `shots.json`，逐镜头排队生成 | **选择 shots.json…**、**开始批量生成**、**启动 ComfyUI**、**暂停**、**放弃任务**；勾选 **覆盖已存在的镜头**、**跨镜接力（Motion Context）**、**SLA 稀疏加速（0.85）**、**RDNA3 Flash Attention**；下拉 **硬件档位**、**画幅/清晰度** |
| ④ 拼接 + 字幕 + 自动配音 | 成片、字幕与配音 | **拼接成片并生成字幕**、**把字幕烧进画面**、**自动TTS配音（含旁白）**、**温控日志**、**打开输出目录**、**台词音色**、**旁白音色**、**女主音色**、**配音引擎**、**试听**、**人脸体检** |

界面里还有实时温度显示与进度条；「试听」会用当前音色念一句样例（临时文件，用系统播放器打开）。

### 3. 导入 / 生成参考图

在 GUI ① 区，拖入照片即导入；也可点「按描述生成参考图」。命令行等价写法：

```powershell
cd C:\ComfyUI\ai\pipeline
C:\ComfyUI\ai\python_embeded\python.exe make_character_ref.py --name hero --prompt "22-year-old Chinese woman, long black hair, pale blue silk hanfu with silver embroidery, full body, neutral expression, plain background, photorealistic"
```

生成的参考图保存到 `refs\hero.png`，同时复制到 `ComfyUI\input\novel_ref_hero.png` 供工作流使用。

### 4. 切割长文

长篇小说建议先切块，再逐块转 JSON：

```powershell
C:\ComfyUI\ai\python_embeded\python.exe split_novel.py --input novel.txt --outdir out --parts 8
```

GUI ② 区的「切割文章…（先切长文）」提供同样的功能，份数默认按每份约 500 字自动估算，可在对话框中手动调整。

### 5. 小说转 JSON

用本地大模型把小说文本拆成 `shots.json`：

```powershell
C:\ComfyUI\ai\python_embeded\python.exe text_to_json.py --input novel.txt --out shots.json
```

分镜提示模板见 `llm_prompt_zh.example.txt`（**示例模板**；复制为 `llm_prompt_zh.txt` 后自行修改，代码优先读 `llm_prompt_zh.txt`）。`shots.json` 的三种常见形状由 `shots_io.py` 自动识别：平铺（推荐）、分块分镜稿（`blocks`）、按场次分组（`scenes`）。字段不完整时会直接提示缺什么，而不是抛 `KeyError`。

### 6. 批量生成

先确保 ComfyUI 已启动（默认 8188 端口），再执行：

```powershell
cd C:\ComfyUI\ai\pipeline
C:\ComfyUI\ai\python_embeded\python.exe run_batch.py --shots shots.json
```

常用参数：

```powershell
# 只跑第 2 到第 4 个镜头
... run_batch.py --shots shots.json --start 2 --end 4

# 覆盖已存在的镜头
... --overwrite

# 只打印将要提交的请求，不真的跑
... --dry-run --start 1 --end 1

# 关闭温度等待
... --no-guard

# 临时切换硬件档位
... --profile rdna3_low
```

生成行为：一次只排一个镜头，避免 20G 显存 OOM；自动把角色参考图复制到 `ComfyUI\input\` 并接给 `ref_images`；自动排队、轮询、超时 `/interrupt`、失败重试 1 次；成功后把视频移动到 `output\novel\<project>\shot_001.mp4`；日志写入 `pipeline\logs\run_<project>_<时间>.log`。中断后重新执行会自动跳过已生成的镜头。

### 7. 拼接 + 字幕 + 配音

```powershell
C:\ComfyUI\ai\python_embeded\python.exe assemble.py --shots shots.json --project demo_novel
```

输出：

```
output\novel\<project>\<project>_draft.mp4   仅拼接
output\novel\<project>\<project>.srt         字幕文件
output\novel\<project>\<project>_final.mp4   带内嵌字幕（mov_text，可开关）
```

把字幕烧进画面（会重新编码，稍慢）：

```powershell
... assemble.py --shots shots.json --burn
```

需要自动配音时加 `--tts`（依赖 `edge-tts` 或已填写凭据的讯飞 TTS，详见 [`configuration.md`](configuration.md)）：

```powershell
... assemble.py --shots shots.json --tts
```

## 硬件档位

档位文件在 `profiles/*.json`。选择方式：`config.json → hardware.profile`、GUI 的「硬件档位」下拉，或命令行 `run_batch.py --profile <name>`。**优先级：命令行 > 档位 > `config.json` 默认值。**

| 档位 | 适用 | FA | SLA | 批次上限（5s / 短镜） | 状态 |
|---|---|---|---|---|---|
| `rdna3_high` | 7900 XTX 24G | 开 | 开 | 2 / 5 | **未实机验证**（SLA 需节点存在，不承诺性能） |
| `rdna3_mid` | 7900 XT 20G | 开 | 关 | 2 / 5 | **7900 XT 已验证（FA）** |
| `rdna3_low` | 7900 GRE 16G / 7800 XT / 7700 XT / 7600 等 ≤16G | 关 | 关 | 1 / 2 | **未实机验证**，只做安全降级 |
| `nvidia_infra` | NVIDIA 基础设施版 | 关 | 关 | 2 / 5 | **未做性能测试**，仅基础设施 |

- `python hw_profile.py --list` 列出档位；`python hw_profile.py --show rdna3_mid` 查看单个档位；`python hw_profile.py --detect` 只做保守的后端猜测（不导入 torch、不跑 GPU）。
- **首次运行建议先跑 `python hw_profile.py --detect` 查看建议档位，或在 GUI「硬件档位」里手动选择；自动识别只是保守匹配，不保证命中，请以实际型号/显存为准。**
- FA / SLA 节点未注册时，`run_batch.py` 会自动关闭对应加速并告警，避免提交未知节点。
- 低显存档与未实测型号不承诺性能，属于「分档兼容、未完全验证」；8GB 卡不推荐用于生产。

## 配置（config.json 关键项）

`config.json` 是**占位符模板**：讯飞凭据为 `YOUR_*` 占位，默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 布局书写，**请按本机安装目录修改**。逐项说明见 [`configuration.md`](configuration.md)。

| 分组 | 关键键 | 默认值 | 说明 |
|---|---|---|---|
| 连接 | `comfy_url` | `http://127.0.0.1:8188` | ComfyUI HTTP 端点，仅本机回环 |
| 路径 | `comfy_root` | `C:/ComfyUI/ai/ComfyUI` | ComfyUI 安装目录，需按本机修改 |
| 角色 | `character_ref` | `refs/hero.png` | 默认角色参考图路径 |
| 模型 | `models.*` | 各模型文件名 | **模型权重不随包分发**，需自行下载并放到对应目录 |
| 生成 | `generation.*` | 768×512、4 步、CFG 1.0、fps 24、LoRA 1.0 | 含 `face_guard`、`rdna3fa` 与 `generation.sla` 稀疏加速块 |
| 硬件 | `hardware.*` | `profile: rdna3_mid`、`backend: rocm`、批次上限 | 档位与批次保护、帧数告警阈值 |
| 路径 | `paths.*` | `refs` / `../ComfyUI/output/novel` / `logs` | 参考图、输出、日志目录 |
| 大模型 | `llm.*` | 端点 `1234` / `11434`、`model` 留空 | 本地 LLM 端点与生成参数 |
| 配音 | `tts.*` | `engine: edge`，讯飞凭据为占位符 | **讯飞 `app_id / api_key / api_secret` 需自己填写** |
| 保护 | `guard.*` | `enabled: false`、暂停 88°C、恢复 75°C | 温度等待、超时、轮询等保护项 |

> 说明：开源基线版已移除无人读取的 `tts.xfyun.api_password` 键，配音凭据只使用 `app_id / api_key / api_secret`。

## 常用命令

以下命令均在流水线目录（示例为 `C:\ComfyUI\ai\pipeline`）下执行，`python.exe` 路径按本机实际解释器调整。

```powershell
# 硬件档位
python hw_profile.py --list
python hw_profile.py --show rdna3_mid
python hw_profile.py --detect

# 批量生成
python run_batch.py --shots shots.json
python run_batch.py --shots shots.json --start 2 --end 4
python run_batch.py --shots shots.json --overwrite
python run_batch.py --shots shots.json --dry-run --start 1 --end 1
python run_batch.py --shots shots.json --profile rdna3_low

# 拼接 / 字幕 / 配音
python assemble.py --shots shots.json --project demo_novel
python assemble.py --shots shots.json --burn
python assemble.py --shots shots.json --tts

# 小说拆分镜
python text_to_json.py --input novel.txt --out shots.json
python split_novel.py --input novel.txt --outdir out --parts 8

# 参考图
python make_character_ref.py --name hero --prompt "<人物描述>"
```

## 目录结构

```
pipeline/
  启动流水线.bat          三步 GUI 启动器
  启动流水线_V2.bat       启动器（V2）
  0_启动ComfyUI.bat       只启动 ComfyUI
  1_生成参考图.bat        参考图生成 / 导入
  2_批量生成视频.bat      批量生成
  3_拼接字幕.bat          拼接 + 字幕
  pipeline_gui.ps1        GUI 实现
  run_batch.py            批量生成驱动
  assemble.py             拼接、字幕、配音、锐化
  text_to_json.py         小说 → shots.json
  split_novel.py          长文切分
  shots_io.py             shots.json 读取与形状识别
  hw_profile.py           硬件档位工具
  profiles/*.json         硬件档位定义
  make_character_ref.py   角色参考图生成
  make_face_ref.py        裁脸部参考图
  check_faces.py          人脸质量打分
  fix_framing.py          宽景别改写为近景
  recut_shots.py          分镜切碎
  import_storyboard.py    外来分镜稿兼容转换
  still_to_video.py       静帧 → 视频
  upscale_video.py        2x Real-ESRGAN 超分
  restore_face.py / restore_faces_detailer.py / face_swap_video.py  修脸工具
  tts_xfyun.py            讯飞 TTS
  preview_tts.py          配音试听
  config.json             配置（占位符模板）
  llm_prompt_zh.example.txt 分镜示例模板（可复制为 llm_prompt_zh.txt）
  shots.example.json      示例分镜
```

部分辅助脚本（修脸、改景别、分镜切碎、外来稿转换、超分等）只提供命令行入口，通过上述命令使用，未在 GUI 中暴露。

## 常见问题

排障从 [`docs/faq.md`](docs/faq.md) 开始，覆盖：启动顺序与 8188 端口、连接 LM Studio / Ollama、`max_tokens` 截断、批次保护提示、显存不足（OOM）、FA / SLA 节点缺失告警、ffmpeg 缺失、`edge-tts` 未安装、配音无声、字幕不显示、参考图脸崩 / 身份漂移、自定义非 `C:\ComfyUI` 路径、N 卡能做什么、如何选择硬件档位、日志位置，以及如何先用 1~2 个镜头验证整条流水线。

批处理日志在 `pipeline\logs\run_<project>_<时间>.log`，GUI 内也显示实时日志；温度保护日志在 `TempGuard\guard.log`。

## 安全提示

- 本流水线只监听**本机回环**端口：ComfyUI `8188`、LM Studio `1234`、Ollama `11434`。**不要把这些端口暴露到公网。**
- 启动脚本使用 `-ExecutionPolicy Bypass` 以便双击运行；企业或受限环境请改用脚本签名或受限执行策略。
- 开源版**不会在运行时自动联网安装依赖**。缺少 `edge-tts`、ffmpeg 等依赖时会明确报错，请按提示手动安装（例如 `pip install edge-tts`、`pip install imageio-ffmpeg`）。
- 杀毒软件（火绒 / Windows Defender）可能误报 `.bat`/`.ps1`：核对 `integrity.json`/发布包 SHA256 后，把 `pipeline` 目录加入信任；企业环境可改用脚本签名 + `RemoteSigned`。详见 [`docs/faq.md`](docs/faq.md) 第 17 条。
- `TempGuard\` 温控守护与 `..\AutoLaunch_ComfyUI.bat` 是可选的本机工具，**不在仓库内**；缺失时 `run_batch.py` 会跳过温度等待，不影响生成。

## N 卡边界

N 卡版（对应 `nvidia_infra` 档）**只保基础设施**：模型加载、批次调度、磁盘与温度保护、拼接与字幕等通用能力。

- FA（RDNA3 FlashAttention）与 SLA（稀疏加速）都是 **AMD 专属**加速，N 卡没有对应节点，N 卡版默认关闭。
- **不做优化与性能测试承诺**，不承诺帧率与显存表现；「能跑通」不等于「性能达标」。
- 多显卡兼容优化只在 A 卡版推进。
- N 卡结论一律为 **「未实机验证」**，详见 [`docs/compatibility.md`](docs/compatibility.md)。

## License & credits

- **项目许可证：MIT**，见 [`LICENSE`](LICENSE)。MIT 仅适用于本项目自身的代码，**不覆盖任何第三方组件与模型权重**。
- **作者 / 署名**：B站：弑神者十香 · github：canglongfei。
- **第三方组件**：ComfyUI、ffmpeg、imageio-ffmpeg、edge-tts、OpenCV、numpy、websocket-client、requests 等，许可与用途见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。
- **模型权重不随仓库分发**：MiniMax H3、Qwen、LoRA、超分模型等需用户自行下载，并自行确认各自的许可与使用条款。
