# Novel2Drama 常见问题（FAQ）

> 适用版本：v2.0.0（开源基线）。本文只描述现象与排查方向，**不构成对未实测型号的性能承诺**。
> 事实口径：目前只有 **AMD RX 7900 XT 20G（gfx1100）** 做过深度实测；其余型号均为「分档兼容、未完全验证」，结论一律标注 `[未实机验证]`。N 卡只提供基础设施，不做性能承诺。
> `config.json` 是占位符模板：讯飞凭据为 `YOUR_*`，默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 书写，请按本机安装目录修改。

---

## 1. 启动顺序是什么？8188 端口没起来怎么办？

**现象**：点「开始批量生成视频」后长时间卡住，或报错连接被拒绝、`Connection refused`；GUI 日志反复提示等不到 ComfyUI。

**原因**：流水线通过 HTTP 调用 ComfyUI 的 `/prompt`、`/history` 等接口，ComfyUI 必须先启动并监听 `8188` 端口；默认 `config.json` 里 `comfy_url = http://127.0.0.1:8188`。启动顺序应为：**先起 ComfyUI（或用 `启动流水线.bat` 自动拉起），等它就绪，再跑生成**。

**处理**：
1. 双击 `0_启动ComfyUI.bat`（或 `启动流水线.bat`，它会在点「生成参考图 / 开始批量生成」时自动启动 ComfyUI 并等待就绪）。
2. 等日志出现就绪提示，或浏览器访问 `http://127.0.0.1:8188/` 能看到 ComfyUI 界面。
3. 确认端口没被占用：`config.json → comfy_url`；若改过端口，这里要同步改。
4. 只监听本机回环，不要把 8188 暴露到公网。

---

## 2. 怎么连本地大模型（LM Studio / Ollama）？

**现象**：文本转分镜（`text_to_json.py`）没反应，或生成结果不完整、返回空，日志提示连不上模型端点。

**原因**：本地 LLM 端点写在 `config.json → llm.endpoints`，默认依次尝试 `http://127.0.0.1:1234/v1`（LM Studio）与 `http://127.0.0.1:11434/v1`（Ollama）。端点没启动、端口不一致、或模型没加载，都连不上。

**处理**：
1. 先启动 LM Studio 或 Ollama，确认服务在监听：LM Studio 默认 `1234`，Ollama 默认 `11434`。
2. 核对 `config.json → llm.endpoints` 与实际端口一致。
3. `llm.model` 留空表示用端点默认模型；如需指定，填模型名。
4. 只做本机回环调用，不要把 1234/11434 暴露到公网。

---

## 3. JSON 被 max_tokens 截断了怎么办？

**现象**：长小说分镜生成到一半就断了，最后一个镜头只有半个 prompt，日志或输出里 JSON 语法不完整、解析报错。

**原因**：本地 LLM 单次生成有 token 上限，`config.json → llm.max_tokens` 默认 `16384`，`llm.max_chars_per_call` 默认 `6000`。小说越长，越容易在单次调用里被截断。

**处理**：
1. 把长文本**分块**喂给模型（如按章节/段落切片），每块再拼成 `shots.json`，避免单次超限。
2. 适当调大 `llm.max_tokens`（仍受本机显存与上下文长度约束）；调小 `max_chars_per_call` 可减少单次压力。
3. 生成后先用 `shots.io` 的形状校验（平铺 / `blocks` / `scenes` 三种都认），确保 JSON 完整再批量跑。
4. 若模型本身上下文不够，优先分块，而不是无限加大 `max_tokens`。

---

## 4. 出现「批次保护」提示，跑不完怎么办？

**现象**：`run_batch.py` 退出码 2，或 GUI 弹窗提示批次超限，只跑了一部分镜头就停下。

**原因**：为防止一次性提交过多镜头撑爆显存，脚本做了批次保护：`rdna3_high`/`rdna3_mid`/`nvidia_infra` 档下，`5s` 及更长镜头每批上限 `2`，短于 `4.5s` 的镜头每批上限 `5`（`rdna3_low` 档更保守：`1` / `2`）。超限会直接停止，避免 OOM。

**处理**：
1. **推荐**：按提示分块跑，如 `--start 1 --end 20`，下一块再 `--start 21 --end 40`。
2. 确实要一次性跑大批次，可加 `--allow-big-batch`（命令行）或按 GUI 弹窗确认只跑前 N 镜——但低显存档下风险自担。
3. 想降低显存压力，优先降分辨率/关 FA/SLA，而不是绕过批次保护。

---

## 5. 显存不足（OOM / out of memory）怎么处理？

**现象**：生成报 `out of memory`、ComfyUI 侧 OOM、或跑几个镜头后卡死、被 `/interrupt` 打断。

**原因**：主模型（int8 H3）+ 32B 量化 CLIP + 视频/音频 VAE + LoRA 同时常驻，7900 XT 20G 实测单镜头占用约 18.3~18.6GB（`[已实机验证]`，仅限该型号）。显存更小或批次过大时会超出。

**处理**：
1. 确认自己的档位：`config.json → hardware.profile`，或 `run_batch.py --profile rdna3_low`。
2. 降低单镜压力：降分辨率、缩短单镜时长、批次设为 1（`rdna3_low` 默认就是 1/2）。
3. 关闭 FA/SLA：`--rdna3fa` 去掉、`--sla 0.85` 去掉；低档默认已关。
4. ComfyUI 启动参数属启动器范围（如 `--reserve-vram 3 --enable-dynamic-vram`），以实际启动脚本为准；仓库不承诺该参数组合。
5. 从失败镜头继续：`run_batch.py --shots … --start <失败镜号>`，已生成镜头会自动跳过。
6. 每 10~20 镜重启一次 ComfyUI，清显存碎片；长镜头（>180 帧）会触发告警，建议单镜 ≤6 秒。

---

## 6. 出现「FA / SLA 节点缺失」告警是什么？

**现象**：日志提示 FA（RDNA3 FlashAttention）或 SLA 稀疏加速节点未注册，已自动关闭；或提交后 ComfyUI 报未知节点。

**原因**：FA 是面向 `gfx1100` 的 RDNA3 专属节点，SLA 是 ROCm 专属节点。当当前环境没有对应节点（非 gfx1100、ROCm 未装、节点未注册）时，脚本会检测并自动关闭并告警，避免提交失败。

**处理**：
1. **FA**：脚本会探测 `/object_info/ApplyRDNA3FlashAttention`，未注册则自动关闭并告警，可忽略；想强制尝试用 `--rdna3fa`。
2. **SLA**：节点未注册时也会自动关闭并告警。当前仅 7900 XT（gfx1100）验证过 FA；SLA 与 `rdna3_high` 档的 SLA 组合 `[未实机验证]`。
3. N 卡或低档 A 卡请保持 FA/SLA 关闭，用 `rdna3_low` / `nvidia_infra` 档。

---

## 7. ffmpeg 缺失，拼接/字幕报错怎么办？

**现象**：拼接或烧字幕时报错，提示找不到 ffmpeg、`ffmpeg` 命令不存在，或 `Unable to open ... srt`。

**原因**：拼接、字幕、配音后处理都依赖 ffmpeg。脚本优先用 `imageio-ffmpeg` 提供的可执行文件，找不到再回退到系统 `PATH` 里的 `ffmpeg`；两者都没有就会报错。

**处理**：
1. 安装 `imageio-ffmpeg`：`pip install imageio-ffmpeg`（自带 ffmpeg 二进制，无需额外配置）。
2. 或安装系统 ffmpeg 并加入 `PATH`，确保命令行能直接运行 `ffmpeg`。
3. 烧字幕需要带 `libass` 的 ffmpeg 构建；`assemble.py --burn` 会重新编码，耗时略长。
4. 若脚本报 `Unable to open …srt`，通常是「没有字幕内容」而非 ffmpeg 缺失，见下一条与第 10 条。

---

## 8. edge-tts 未安装，配音怎么没了？

**现象**：勾选「自动 TTS 配音」后没有音频，日志提示 `edge-tts 未安装`，或配音被跳过。

**原因**：开源版**不再运行时自动联网安装依赖**，缺依赖会明确报错。Edge-TTS 默认引擎需要用户自行安装 `edge-tts` 包。

**处理**：
1. 执行 `pip install edge-tts`（文档建议 7.4.2，以 PyPI 实际版本为准）。
2. 重新运行带 `--tts` 的命令或勾选 GUI 的自动配音。
3. 想临时切换引擎对比：`assemble.py --shots … --tts --tts-engine edge --tts-voice zh-CN-XiaoxiaoNeural --narrator-voice zh-CN-YunjianNeural`。
4. 离线/受限网络环境请预先装好依赖，脚本不会静默联网。

---

## 9. 配音没有声音，或台词和旁白不对？

**现象**：成片没有配音轨、只有背景音，或旁白/台词音色不对、没按情绪走。

**原因**：
1. 分镜 JSON 里没有 `dialogue` / `narration` 字段（或字段名不同），脚本认为「没有台词/旁白」，会跳过 TTS，只出字幕甚至 0 条字幕。
2. 引擎选错：默认引擎是 `edge`（`config.json → tts.engine`），讯飞需要填好凭据并切到 `tts.xfyun.api = v2`。
3. 讯飞凭据未填（占位符 `YOUR_*`）或账号未开通对应音色。

**处理**：
1. 确认 `shots.json` 的每个镜头含 `dialogue` / `narration`；外来分镜稿先用 `import_storyboard.py` 转换（会补 `narration`、`emotion` 等字段）。
2. 引擎为 `edge` 时确保已 `pip install edge-tts`；为讯飞时填好 `config.json → tts.xfyun` 的 `app_id / api_key / api_secret`（或改用环境变量 `XFYUN_APP_ID / XFYUN_API_KEY / XFYUN_API_SECRET`）。
3. 用 `python tts_xfyun.py --probe` 清点账号里真正可用的发音人。
4. 讯飞超拟人（`api = super`）需在控制台单独开通，未开通会返回 `11200 licc limit`。

---

## 10. 字幕不显示，或烧字幕报 `Unable to open ...srt`？

**现象**：`demo_novel.srt` 生成了但播放器里看不到字幕；或 `--burn` 时 ffmpeg 报 `Unable to open ...srt`。

**原因**：字幕由 `shots.json` 的 `dialogue` / `narration` 生成。若字段缺失（常见于 AStudio / 大模型直接吐的其它形状分镜稿），会生成 **0 条字幕**，ffmpeg 找不到有效 srt 就报错。

**处理**：
1. 检查 `shots.json` 是否有 `dialogue` / `narration`；没有就用 `import_storyboard.py` 转换外来稿，它会把 `narration_text` → `narration`、`emotion_hint` → `emotion`。
2. 确认输出目录里 `*.srt` 非空；空文件会导致烧字幕失败。
3. 播放器看不到字幕时，确认用的是带字幕的 `demo_novel_final.mp4`（mov_text 软字幕）或 `--burn` 的硬字幕版本。

---

## 11. 参考图脸崩 / 角色身份变了怎么办？

**现象**：生成的人物脸糊、五官漂移，或男女/角色身份互换，同一项目里角色不像同一个人。

**原因**：H3 在**远景 + 大动作**下容易糊脸（脸只有十几像素、4 步采样来不及收敛）；另外 prompt 里没有 `<Picture 1>` 锚点，或参考图用错（如拿女主图生成男主），都会导致身份漂移。

**处理**：
1. **改景别**：`Wide shot` → `Medium close-up`，动作改小（跑 → 停步喘气），prompt 带 `sharp focus on the face, no motion blur`。脚本的**人脸保护**会自动把漏网的宽景别改写成中近景，日志可见，可用 `--no-face-guard` 关闭。
2. **统一参考图**：所有镜头共用同一张 `hero.png`；每条 prompt 以 `<Picture 1> is the protagonist: …` 开头并逐字重复外貌/服装，只改动作、机位、环境。
3. **只重跑那一镜**：改该镜头 `seed`（+100），`run_batch.py --shots … --start N --end N --overwrite`。
4. **加质量**：GUI 清晰度选「标准/高清」（6/8 步），或 `--steps 6 --lora 0.85`（更慢但更稳）。
5. 用 `python check_faces.py --dir <项目目录>` 或 GUI【人脸体检】打分，低于 65 分的镜头列出来重点处理。
6. 参考图脸部太小可裁一张 `refs/hero_face.png`（`make_face_ref.py`），近景加成有限，优先改景别。

---

## 12. 我的路径不是 `C:\ComfyUI`，要怎么改？

**现象**：按文档操作报找不到文件、路径不存在，或参考图/输出位置不对。

**原因**：`config.json` 的默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 布局书写（`comfy_root`、`paths.refs/output/logs` 等），本机安装目录不同就需要同步修改。

**处理**：
1. 打开 `config.json`，修改 `comfy_root`、`paths.refs`、`paths.output`、`paths.logs` 为你的实际目录。
2. 修改 `character_ref` 指向你的参考图。
3. `llm.endpoints`、`comfy_url` 按本机端口调整。
4. 启动类 `.bat` 里的 `%~dp0` / Python 路径按实际目录调整（以你本地启动脚本为准）。
5. 改完先用 `run_batch.py --dry-run --shots shots.json --start 1 --end 1` 验证路径与参数。

---

## 13. N 卡能做什么、不能做什么？

**现象**：在 NVIDIA RTX 上运行，或不确定 N 卡能否获得同样加速效果。

**原因**：RDNA3 FA 与 SLA 都是 **AMD 专属**加速，N 卡没有对应节点；N 卡版只提供**基础设施**能力。

**处理**：
- **能做**：模型加载、批次调度、磁盘/温控保护、拼接与字幕等通用能力；使用 `nvidia_infra` 档。
- **不能做 / 不承诺**：不含 AMD 专属加速，**不做优化与性能测试承诺**，不承诺帧率与显存表现。
- 多显卡兼容优化只在 A 卡版推进。
- 使用建议：用 `nvidia_infra` 档，保持 FA/SLA 关闭；能跑通不等于性能达标，结论 `[未实机验证]`。

---

## 14. 怎么选硬件档位？

**现象**：不知道该用哪个档位，担心选错导致 OOM 或加速不生效。

**原因**：档位把显存、FA/SLA、批次上限绑定成一组安全配置，选错会低估显存风险或开启不适用的加速。

**处理**：
1. 用工具自动建议（保守猜测，不跑 GPU）：`python hw_profile.py --detect`，会给出 GPU 型号、显存与建议档位。
2. 手动指定：`config.json → hardware.profile`，或临时覆盖 `run_batch.py --profile <name>`。优先级：**命令行 > 档位 > config 默认值**。
3. 各档位：

| 档位 | 适用 | FA | SLA | 批次上限（5s / 短镜） | 状态 |
|---|---|---|---|---|---|
| `rdna3_high` | 7900 XTX 24G | 开 | 开 | 2 / 5 | `[未实机验证]`（SLA 需节点存在） |
| `rdna3_mid` | 7900 XT 20G | 开 | 关 | 2 / 5 | 7900 XT 20G **`[已实机验证]`**（FA） |
| `rdna3_low` | 7900 GRE 16G / 7800 XT / 7700 XT / 7600 等 ≤16G | 关 | 关 | 1 / 2 | `[未实机验证]`，仅安全降级 |
| `nvidia_infra` | NVIDIA 基础设施 | 关 | 关 | 2 / 5 | 未做性能测试 |

4. 未实测型号不承诺性能，属于「分档兼容、未完全验证」。

---

## 15. 日志在哪里看？

**现象**：想确认生成进度、失败原因，或排查某一步卡在哪。

**原因**：流水线把运行日志写到固定目录，GUI 里也能看到实时日志。

**处理**：
1. 批处理日志：`pipeline\logs\run_<project>_<时间>.log`。
2. GUI 窗口内显示实时日志，跑完自动打开输出目录。
3. 温度保护日志：整机级 `TempGuard\guard.log`；温度探针 `TempGuard\lib\TempProbe.exe`。
4. 生成时 `run_batch.py` 会打印人脸保护、温度等待、重试、跳过等关键事件，优先看这些行。

---

## 16. 如何先跑 1~2 个镜头验证整条流水线？

**现象**：第一次部署，想用最小成本确认环境、路径、参数都正常，不想直接跑整片。

**原因**：整片耗时长（61 镜约 4~5 小时），先小规模验证可快速暴露路径、显存、节点、依赖等问题。

**处理**：
1. **只看不跑**：`run_batch.py --shots shots.json --dry-run --start 1 --end 1`，确认将提交的 API 图与参数正确。
2. **实跑两镜**：`run_batch.py --shots shots.json --start 1 --end 2`。
3. 跑完检查：输出 `output\novel\<project>\shot_001.mp4`、`shot_002.mp4` 存在且画面正常。
4. 再用 `assemble.py --shots shots.json --project <project>` 验证拼接/字幕链路。
5. 两镜通过后再扩大到分块批量；长片建议每 10~20 镜重启一次 ComfyUI。

---

## 17. 杀毒软件（火绒 / Windows Defender）报毒或拦截怎么办？

**现象**：下载后双击 `启动流水线_V2.bat` / `pipeline_gui.ps1` 被杀毒软件拦截，或提示“未知脚本 / 高风险操作”。

**原因**：脚本会启动 PowerShell、调用 python/ffmpeg、监听本机端口，行为特征容易被启发式规则误判；开源版没有代码签名。

**处理**：

1. 先核对文件完整性：比对 `integrity.json` 或发布包里的 `RELEASE_MANIFEST.json`（SHA256）。
2. 在杀毒软件中把 `pipeline` 目录加入信任/白名单（火绒：防护中心 → 信任区；Defender：病毒和威胁防护 → 排除项）。
3. 企业/受限环境：把启动参数里的 `-ExecutionPolicy Bypass` 改为 `-ExecutionPolicy RemoteSigned`，并给脚本签名。

**说明**：仓库不包含 exe 安装器，也不会在运行时自动联网安装依赖；仍不放心可在虚拟机或隔离目录先跑 `tests/` 离线自检。

## 附：通用排查顺序

1. 看日志 → 2. 确认 ComfyUI 在 8188 就绪 → 3. 确认档位与显存匹配 → 4. 确认依赖（ffmpeg / edge-tts / websocket-client）已装 → 5. 确认 `config.json` 路径与凭据 → 6. 用 `--dry-run` 缩小范围 → 7. 再小批实跑。

> 未实测型号的兼容结论一律为 `[未实机验证]`，请勿据此对特定型号做性能或稳定性承诺。
