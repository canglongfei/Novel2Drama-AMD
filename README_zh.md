# 小说转短剧流水线（MiniMax H3 / 20G 显存）

> **开源基线版（2026-12-17 冻结）**：讯飞凭据已清空为占位符；默认路径按 ComfyUI 便携版 `C:\ComfyUI\ai\...` 布局书写，请按本机安装目录修改。仅在 AMD RX 7900XT 20G（gfx1100）上深度实测，其他 7000 系为分档兼容、未完全验证。

目录：`C:\ComfyUI\ai\pipeline\`

## 最省事：双击 `启动流水线.bat`

会打开一个小窗口，三个按钮对应三步：

1. **导入已有照片 / 按描述生成参考图**
2. **选择 shots.json → 开始批量生成视频**
3. **拼接成片并生成字幕**

窗口里能看到实时日志，跑完自动打开输出目录。  
不用敲任何命令。

**会自动做的事**：

- 点“生成参考图”或“开始批量生成”时，如果 ComfyUI 没开，会自动启动并等待就绪；
- `shots.json` 不存在时，自动从示例复制一份；
- 每个镜头开始前自动检查 GPU 温度（≥88°C 暂停，≤75°C 继续）；
- 失败自动重试一次，超时自动中断；
- 已生成的镜头自动跳过，中断后接着跑。

也可以单独双击：

- `1_生成参考图.bat`：把照片拖到它上面 = 直接导入；不带照片双击 = 打开图形界面
- `2_批量生成视频.bat`：默认读 `shots.json`；也可把 `shots.json` 拖到它上面
- `3_拼接字幕.bat`：默认读 `shots.json`；也可拖入
- `0_启动ComfyUI.bat`：只启动 ComfyUI

---

已经实测跑通一条 5 秒镜头：  
`C:\ComfyUI\ai\ComfyUI\output\novel\demo_novel\shot_001.mp4`  
人物脸和衣服与 `refs\hero.png` 一致。

---

## 阶段一：单镜头 / 参考图节点配置

### 1. 角色参考图（只做一次）

已经生成：`pipeline\refs\hero.png`（768×1024，蓝衣古装女子）。

要换角色，重新生成：

```powershell
cd C:\ComfyUI\ai\pipeline
C:\ComfyUI\ai\python_embeded\python.exe make_character_ref.py --name hero --prompt "22-year-old Chinese woman, long black hair, pale blue silk hanfu with silver embroidery, full body, neutral expression, plain background, photorealistic"
```

它会：

- 用 `realvisxlV50_v50LightningBakedvae_full_fp16.safetensors` 生成 768×1024
- 保存到 `pipeline\refs\hero.png`
- 同时复制到 `ComfyUI\input\novel_ref_hero.png`

### 2. H3 单镜头节点连接（UI 里照这个连）

```
OTUNetLoaderW8A8 (MiniMax-H3-Ref2VA-int8_convrot) ─┐
LoraLoaderBypassModelOnly (4step comfyui LoRA) ────┤
                                                    ├→ KSampler.model
CLIPLoader (qwen3-vl-32b-int8, type=minimax) ──┐    │
VAELoader (MiniMax-H3-video_vae) ──────────────┤    │
VAELoader (MiniMax-H3-audio_vae) ──────────────┤    │
LoadImage (novel_ref_hero.png) ────────────────┤    │
                                                └→ MiniMaxH3ReferenceToVideo
                                                     ├→ positive → KSampler.positive
                                                     ├→ LATENT   → KSampler.latent_image
                                                     └→ （negative 也接同一个 positive）
KSampler → VAEDecode (video vae) ─┐
         → VAEDecodeAudio (audio vae) ─┐
                                        └→ CreateVideo (fps=24, audio 接 VAEDecodeAudio)
                                             → SaveVideo (format=auto)
```

`MiniMaxH3ReferenceToVideo` 的 `ref_images` 是自动增长的，点“添加参考图”，接 `LoadImage` 的输出。

### 3. 20G 显存稳定参数（768×512 多镜头）

| 参数 | 值 |
|---|---|
| 分辨率 | 768 × 512 |
| 长度 | 124 帧（5 秒，H3 必须是 17k+5） |
| 步数 | 4（4-step turbo LoRA） |
| CFG | 1.0 |
| Sampler | euler |
| Scheduler | simple |
| LoRA 强度 | 1.0 |
| fps | 24 |
| 启动参数 | `--reserve-vram 2 --enable-dynamic-vram` |

实测：单镜头约 2.5~3 分钟，显存占用约 18.3~18.6GB，留 2~3GB。

**多镜头人物不崩的关键**：

1. 所有镜头共用同一张 `hero.png`；
2. 每条 prompt 都以 `<Picture 1> is the protagonist: ...` 开头，并逐字重复同一套外貌/服装；
3. 只改变动作、机位、环境、光线；
4. 不要把参考图换成每个镜头随机生成的脸。

---

## 阶段二：JSON 批量生产

### 1. 用本地大模型把小说拆成 JSON

把 `llm_prompt_zh.txt` 全文 + 小说片段喂给本地模型，得到 `shots.json`。结构见 `shots.example.json`：

```json
{
  "project": "demo_novel",
  "character_ref": "hero.png",
  "style": "cinematic Chinese period drama, ...",
  "shots": [
    {
      "id": "001",
      "duration": 5,
      "seed": 101,
      "prompt": "<Picture 1> is the protagonist: ...",
      "dialogue": "这封信……是谁送来的？"
    }
  ]
}
```

- `duration` 填 5 即可，脚本会自动吸附到 124 帧。
- `dialogue` 生成字幕，并在勾选【自动TTS配音】时作为台词配音。
- `narration` 是旁白，`emotion` 决定配音情绪（见“阶段三”）。
- 想复现就固定 `seed`。

支持的 JSON 形状（`shots_io.py` 自动识别，GUI 进度条也认）：

```jsonc
{"project": "...", "shots": [ ... ]}                       // 平铺（推荐）
{"project": "...", "blocks": [{"shots": [ ... ]}, ...]}    // 分块分镜稿（长片）
{"project": "...", "scenes": {"SC01": {"shots": [...]}}}   // 按场次分组
```

形状不对时会直接告诉你缺什么，不会再抛 `KeyError: 'shots'`。

### 2. 启动批处理

先确保 ComfyUI 已启动（8188 端口）。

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

# 只打印将要提交的 API 图，不真的跑
... --dry-run --start 1 --end 1

# 关掉温度等待
... --no-guard
```

行为：

- 一次只排一个镜头，避免 20G 显存 OOM；
- 自动把 `character_ref` 复制到 `ComfyUI\input\` 并接给 `ref_images`；
- 自动排队、轮询、超时 `/interrupt`、失败重试 1 次；
- 成功后把文件从 `output\video\novel\<project>\` 移到  
  `output\novel\<project>\shot_001.mp4`；
- 日志在 `pipeline\logs\run_<project>_<时间>.log`；
- 中断后重新执行会跳过已存在的镜头，不用从头跑。

### 3. 拼接 + 字幕

```powershell
C:\ComfyUI\ai\python_embeded\python.exe assemble.py --shots shots.json --project demo_novel
```

输出：

```
output\novel\demo_novel\demo_novel_draft.mp4   仅拼接
output\novel\demo_novel\demo_novel.srt         字幕文件
output\novel\demo_novel\demo_novel_final.mp4   带内嵌字幕（mov_text，可开关）
```

想把字幕烧进画面：

```powershell
... assemble.py --shots shots.json --burn
```

（ffmpeg 已带 libass，可用；烧字幕会重新编码，慢一点。）

---

## 想让片子更细腻（慢节奏 / 多镜头）

### 1. 写剧本时就按“慢”来

`llm_prompt_zh.txt`（2026-12-02 版）已经把节奏写死：

- 每镜 **4~5 秒**，一个镜头只承载一个信息点（一个动作/一个眼神/一件道具）；
- `narration` **≤22 字**，一镜一句，长句拆成多个镜头，不许挤；
- 镜头数按旁白字数估：**每 18~22 字一个镜头**（400 字 → 20~24 镜）；
- 每 4~6 镜安排一个空镜/细节镜（手、门缝、香灰、月光）给呼吸；
- 运镜只允许 `static / slow push-in / slow pan / rack focus`，动作写 slowly。

### 2. 老分镜一键切碎

```powershell
C:\ComfyUI\ai\python_embeded\python.exe recut_shots.py "C:\novel\demo_novel_第一章_分镜_pipeline.json" ^
    --out "C:\novel\demo_novel_第一章_细分镜.json" ^
    --preview "C:\novel\demo_novel_第一章_细分镜_预览.md" ^
    --max-chars 22
```

实测：15 镜 → **61 镜**（旁白总量 926 字，平均每镜 15.2 字，成片约 4 分 42 秒）。
同一个原始镜头切出来的第 2、3 个子镜会自动换成“近景/手部细节/另一角度”，
避免完全重复的画面。想少一点就 `--max-chars 30`（约 45 镜）。

⚠️ 61 镜 × 4~5 分钟 ≈ **4~5 小时**，建议分块跑：
`run_batch.py --shots … --start 1 --end 20`，下一块再 `--start 21 --end 40`。

---

## 阶段三：自动配音（讯飞 TTS / Edge-TTS）

GUI 勾选【自动TTS配音（含旁白）】即可；引擎、台词音色、旁白音色在 ④ 区下拉框里选，
【试听】按钮会用当前音色念一句样例（临时文件，系统播放器打开）。

### 引擎对比

| 引擎 | 音色 | 特点 |
|---|---|---|
| Edge-TTS（默认） | 晓晓、晓伊、云希、云扬、云健… | 24k，免费；`edge-tts` 已升到 7.4.2，断句/连贯性最好 |
| 讯飞 | 小旭（男·沉稳）、小婧（女·年轻）、小燕、小萍、小峰、许小宝 | 16k（v2 流式版），音色是 2019 年那批；超拟人需开通 |

A/B 样例（同一段旁白+台词，可直接听差别）：

- 示例音频未随仓库分发，可自行用 `assemble.py --tts` 生成。

### 讯飞凭据（开源版已清空，请填自己的）

`config.json → tts.xfyun`：

```json
"xfyun": {
  "app_id": "YOUR_APP_ID_HERE",
  "api_key": "YOUR_API_KEY_HERE",
  "api_secret": "YOUR_API_SECRET_HERE",
  "api": "v2"
}
```

- `api: v2` = 在线语音合成（流式版）。填好凭据后可用音色（以你账号实际开通为准）：
  `xiaoyan / aisjiuxu / aisxping / aisjinger / aisbabyxu / xiaofeng`。
- `api: super` = 超拟人 / 语音合成大模型（聆小璇、聆飞哲…），音质接近真人，
  但需先在讯飞控制台开通“超拟人语音合成”，否则接口返回 `11200 licc limit`。开通后在 GUI 里选
  “聆小璇（超拟人·需开通）”，把 `api` 改成 `super` 即可，代码不用动；
  用 `python tts_xfyun.py --probe` 可随时清点账号里真正能用的发音人。

### 配音为什么不再“人机”

1. **按句合成**：narration / dialogue 先按 `。！？；…` 切句，逐句合成，
   句间 0.18s、句号后 0.26s 停顿——之前整段一口气念、再整体加速是机器味主因。
2. **情绪映射**：`shots.json` 的 `emotion`（平静/温柔/激动/愤怒/悲伤/紧张/恐惧/
   惊讶/欢快）映射成语速+音量+音高，不只看语速。
3. **微抖动**：按文本哈希对语速/音高/音量做 ±1 扰动，避免逐句一个腔调
   （`tts.xfyun.jitter`，设 0 关闭）。
4. **不硬压语速**：一句太长才 atempo 微加速，上限 `max_atempo=1.35`；
   上一镜头配音超长会顺延，不会两个人同时说话。
5. **闪避混音**：背景 30%，人声一出现 sidechain 自动压低背景，配音再走一遍
   轻压缩（`tts.duck`，`--no-duck` 可关）。
6. **响度归一**：整条混音过一遍 `loudnorm`（默认 -16 LUFS），成片不会比别的片子小声
   （`tts.loudnorm`，设 0 关闭）。

### 情绪怎么写（三种都吃）

```jsonc
"emotion": "悲伤"                                   // ① 离散标签（最稳，本地小模型推荐）
"emotion": "压抑的愤怒"                              // ② 自由描述，按关键词归类
"emotion": {"喜":0.0,"怒":0.2,"哀":0.8,"低落":0.6,"平静":0.1},  // ③ 八维向量
"strength": 1.2                                      // 整体强度 0~2，只缩放向量偏移
```

八维 = 喜 / 怒 / 哀 / 惧 / 厌恶 / 低落 / 惊喜 / 平静。要说明的是：
**讯飞 v2 和 Edge 都没有“情感参数”接口**，这八维是被映射成 语速 / 音量 / 音高
（Edge 再折算成 rate / pitch），不是原生情感控制；等讯飞超拟人开通才会更细。
`平静` 权重越高，情绪偏移越收（0.5 倍衰减）。

### 留白（实测比换音色更管用）

| 参数 | 默认 | 位置 |
|---|---|---|
| `pause_ellipsis` | 0.45s | “……”之后（切开单独合成，再插静音） |
| `pause_dash` | 0.35s | “——”之后 |
| `gap_period` | 0.26s | 。！？ 之后 |
| `gap_sentence` | 0.18s | 句内逗号级切分之后 |
| `gap_lead` | 0.15s | 每个镜头开头 |

实测“他停在门口……等了很久。门开了——没有人。”：
“……”后实际静音 **0.47s**、“——”后 **0.29s**。原来整句一口气念、省略号全吞掉，
现在该停的地方真停了，这是最便宜的自然度提升。

### 版本

- **Edge-TTS**：已从 7.3.1 升到 **7.4.2**（PyPI 最新），实测可用。
- **讯飞**：你在用的是 **v2 流式版**（16kHz、2019 年那批音色）；
  最新的是 **超拟人 / 大模型**（24kHz），要控制台单独开通（你现在返回 11200）。
  所以“Edge 比讯飞好听”是正常的，不是配置错了，是音色代际差。

### 命令行

```powershell
# 讯飞配音 + 烧字幕
C:\ComfyUI\ai\python_embeded\python.exe assemble.py --shots shots.json --tts --burn

# 临时换 Edge 对比
... assemble.py --shots shots.json --tts --tts-engine edge `
    --tts-voice zh-CN-XiaoxiaoNeural --narrator-voice zh-CN-YunjianNeural

# 单句试听（不跑视频）
... tts_xfyun.py --text "这封信……是谁送来的？" --voice aisjiuxu --out test.mp3

# 清点账号可用发音人
... tts_xfyun.py --probe
```

---

## 接“别人的”分镜稿（AStudio / 大模型吐的 JSON）

不是所有分镜稿都是本流水线的格式。常见的是这种（例如 `C:\novel\demo_novel_第一章_分镜.json`）：

```jsonc
{ "title": "...", "summary": "...",
  "shots": [ { "id": 1, "duration_sec": 9, "shot_type": "中景/动作",
               "visual": "……", "narration_text": "……",
               "emotion_hint": "低沉克制", "prompt": "Low angle shot of a barefoot man …" } ] }
```

它没有 `narration` / `dialogue` 字段，`assemble.py` 就会认为“没有台词/旁白”，
跳过 TTS、生成 0 条字幕，最后烧字幕时 ffmpeg 报 `Unable to open …srt`。
用转换器一次搞定：

```powershell
C:\ComfyUI\ai\python_embeded\python.exe import_storyboard.py "C:\novel\demo_novel_第一章_分镜.json" `
    --ref refs/hero_male.png `
    --character-desc "a 36-year-old Chinese man with short black hair, lean tired face, light stubble, East Asian features, wearing a plain dark long-sleeve shirt" `
    --max-duration 6
```

转换器做这些事：

| 动作 | 说明 |
|---|---|
| `project ← title` | 输出目录名跟着标题走 |
| `duration ← duration_sec` | 原来被一律当成 5 秒 |
| `narration ← narration_text`、`emotion ← emotion_hint` | 情绪会映射成配音支持的 9 种 |
| `seed` 缺失 → `project:id` 稳定哈希 | 同一份稿重跑可复现 |
| 补 `character_ref` + `character.prompt` | 见下面“主角变外国人” |
| 默认删掉 `text / lettering / caption` 类要求 | 否则 H3 会在画面里糊一排外国字 |

输出 `*_pipeline.json`，直接喂给 `run_batch.py` / `assemble.py`。

### 主角变成外国大胡子是怎么回事

两个原因叠一起：

1. **分镜稿里没有 `<Picture 1>` 锚点**，prompt 只写 `a man` / `bare feet`，
   H3 没有被文字约束到参考图上，就自由发挥成欧美面孔；
2. **参考图本身不对**：`config.character_ref` 还是 `refs/hero.png`（22 岁蓝衣女），
   而这部剧主角是 36 岁的归云。拿女主的图去生成男主，脸自然离谱。

处理方式（已做）：

- 用 `make_character_ref.py` 生成了男主参考图 `refs/hero_male.png`（另有 `hero_face.png`）；
- 转换器把 `character_ref` 写进 JSON（会覆盖 config），并写入 `character.prompt`；
- `run_batch.py` 生成时若发现 prompt 里没有 `<Picture 1>`，但提到了人
  （man/woman/he/she/face/hands…），会自动在前面补
  `<Picture 1> is the protagonist: <人物描述>. `，把脸锚回参考图。
  只有 1 张参考图时才这么做，双人同框不会乱套。

### 关于 AStudio

`F:\AStudio\AStudio.exe` 是 Electron 的 GUI 程序（3.7.1，230MB），
在它的 `app.asar` 里搜不到 `narration_text / duration_sec / emotion_hint` 这套字段，
也没有命令行入口——要接只能做 UI 自动化，性价比很低。
分镜还是用本地大模型 + `llm_prompt_zh.txt`（景别/动作/人物一致性规则都在里面），
再把成品丢给 `import_storyboard.py` 兼容别的来源。

---

## 人脸崩了怎么办（景别 / 动作 / 体检）

H3 在**远景 + 大动作**下必糊脸：脸只有十几像素，4 步采样来不及收敛。
实测同一句 prompt、同一个 seed，只改景别：

| 版本 | 脸宽占画面 | 帧间跳变 | 清晰度 p10 | 体检分 |
|---|---|---|---|---|
| `Wide shot … she runs …`（旧写法） | 13.6% | 20 次 | 98 | 52 分（脸崩） |
| `Medium close-up … glances back …` | 29.9% | 0 次 | 279 | 85 分（OK） |

样例：`output\novel\_bench\shot_b01.mp4`（崩）↔ `shot_b02.mp4`（稳）

### 已经内置的三道防线

1. **写脚本时**：`llm_prompt_zh.txt` 只允许 medium shot / medium close-up /
   close-up / extreme close-up，禁 wide/long/full/establishing shot，
   并要求每个 prompt 带 `sharp focus on the face, no motion blur`；
   动作也只允许回头、抬眼、停步这类小动作。
2. **生成时**：`run_batch.py` 的**人脸保护**（`config.generation.face_guard`）
   会把漏网的 `wide shot / long shot / full shot / establishing shot`
   改写成 `medium close-up`，并补一句对焦要求，日志里会打
   `镜头 S12 人脸保护：远景→中近景 x1，补对焦/无拖影`。不想要就加 `--no-face-guard`。
3. **生成后**：GUI ④ 区【人脸体检】按钮（或 `check_faces.py --dir <项目目录>`）
   逐镜头打分（有脸帧占比 / 脸宽 / 跳变 / 清晰度），低于 65 分的会列出来。

### 崩了怎么救（按性价比排序）

0. **先给存量脚本改景别**（不重写剧本）：

   ```powershell
   C:\ComfyUI\ai\python_embeded\python.exe fix_framing.py "C:\ComfyUI\剧本"          # 只报告
   C:\ComfyUI\ai\python_embeded\python.exe fix_framing.py "C:\ComfyUI\剧本" --write  # 生成 *_fixed.json
   ```

   会把人物镜头里的 `wide/long/full shot` 换成 `medium close-up` 并补对焦句，
   没写 `<Picture N>` 的全景人物镜头只列出来、不擅自改（避免把“空镜摇镜”改成特写）。
1. **只重跑那一镜**：把 shots.json 里该镜头的 `seed` 改掉（+100 就行），
   再 `run_batch.py --shots … --start N --end N --overwrite`。
2. **把景别改近**：`Wide shot` → `Medium close-up`，动作改小（跑→停步喘气）。
3. **加质量**：GUI 清晰度选“标准/高清”（6/8 步），或
   `run_batch.py --steps 6 --lora 0.85`（步数↑脸更稳，单镜慢 50%~100%）。
4. 双人同框崩：确认两人都朝镜头（three-quarter view），别给背影；
   参考图只放一张脸最大的正脸照。

### 参考图小技巧

全身参考图里脸往往只有 90~100 像素，H3 提取身份特征很吃力。可以裁一张脸部特写：

```powershell
C:\ComfyUI\ai\python_embeded\python.exe make_face_ref.py refs/hero.png
```

生成 `refs\hero_face.png`（脸占画面 40% 以上）。实测在**近景**里加成不明显
（近景本身已经够大），远景救不回来——优先改景别，再考虑加这张图：
shots.json 里写 `"ref_image": "refs/hero.png,refs/hero_face.png"`。

---

## 画质：超分与锐化（治“朦胧感”）

“朦胧”主要来自四处：style 里的柔光词、768×512 分辨率、4 步采样、没有后处理。对应三招：

1. **style 自动清洗**（`run_batch.py` 内置）：`soft light / shallow depth of field / film grain /
   35mm film` 会被删掉，补上 `crisp focus, high detail, sharp edges, deep focus`。
2. **成片锐化**（`assemble.py` 默认开）：`unsharp=5:5:0.8`，`--no-sharpen` 可关；
   参数在 `config.tts.unsharp`。
3. **2 倍超分**（`upscale_video.py`，走 ComfyUI 的 Real-ESRGAN）：

```powershell
C:\ComfyUI\ai\python_embeded\python.exe upscale_video.py --video "…\shot_002.mp4"
# 输出同目录 shot_002_x2.mp4：1536×1024，保留音频，再自动 unsharp + CRF16
```

已装模型：`models/upscale_models/RealESRGAN_x2plus.pth`（视频用）、`4x-UltraSharp.pth`（静帧用）。

实测（同尺寸对比高频细节）：

| 处理 | 分辨率 | 细节指标 |
|---|---|---|
| 原始 | 768×512 | 0.0690 |
| 2x 超分 | 1536×1024 | 0.0528（像素变多，逐像素下降正常） |
| 2x + 锐化 | 1536×1024 | 0.0637 |
| 2x + 锐化（缩回 768 对比） | 768×512 | **0.0794（同尺寸样例 +15%，不是固定增益）** |

> 口径提醒：这张表只适合同尺寸前后对比。换图/换裁剪数字会变（shot_002 第 30 帧整帧测为 +83%）；
> `check_faces` 的清晰度不能跨分辨率比（2x 后 118→54 是像素尺度变了，不是变糊）。

单镜 5 秒的超分耗时约 40 秒，61 镜全片多花约 40 分钟。

⚠️ **天体/星空/示意图别指望视频模型**：H3 是人物叙事模型，星点会被糊成光斑。
这类镜头应该用图像模型（realvisxl / juggernaut / 麦橘）出 1024+ 静帧，
再用 ffmpeg `zoompan` 做缓推，锐度高一档。

---

## 过热 / 卡死保护

### 1. 批处理内置温度等待

`run_batch.py` 每个镜头开始前会调用：

```
C:\ComfyUI\ai\TempGuard\lib\TempProbe.exe
```

- ≥88°C：暂停排队，等降到 ≤75°C 再继续；
- 读不到温度（非管理员）：日志提示后继续，不会卡住；
- 单镜头超过 1500 秒：自动 `/interrupt`，重试一次。

### 2. 整机级保护（推荐装一次）

右键管理员运行：

```
C:\ComfyUI\ai\TempGuard\Install-TempGuard-Admin.bat
```

- ≥90°C 挂起 ComfyUI 进程
- ≤75°C 自动恢复
- 日志 `TempGuard\guard.log`

批处理 + 这个计划任务可以同时存在：前者防单镜头卡死，后者防整机过热。

### 3. 长时间挂机建议

- 每 10~20 个镜头重启一次 ComfyUI，清掉显存碎片；
- 内存只剩约 4GB（页面文件已关），如果同时开浏览器可能 OOM；
- 出现 `CUDA out of memory`：把 `--reserve-vram` 调到 3，或把 `run_batch.py` 的 `--start` 从失败镜头继续。

---

## 还差什么

- **超拟人音色**：账号未开通，开通后一声配置切换（见“阶段三”），音质会再上一个台阶。
- **音效库**：可按镜头类型在 `assemble.py` 里混入环境音效。
- **转场**：当前是硬切；需要淡入淡出可在 `assemble.py` 的 ffmpeg 命令里加 `xfade`。