# Novel2Drama

**A ComfyUI pipeline that turns novels into short-drama videos, driven by MiniMax H3.**

> **Open-source baseline (frozen 2026-12-17).** Credentials in `config.json` are placeholders;
> default paths follow a ComfyUI portable layout (`C:\ComfyUI\ai\...`) — change them to match your
> local installation. **Deep testing was performed only on AMD RX 7900 XT 20G (gfx1100)**; other
> 7000-series models are treated as *tiered-compatible, not fully verified*. The NVIDIA variant
> provides infrastructure only and makes no performance promises.

Pipeline directory: `C:\ComfyUI\ai\pipeline\`

---

## Overview

Novel2Drama converts a novel into a short video in three steps:

1. **Prepare a character reference image** (from a photo, or generated from a description).
2. **Generate shots in batch** from a `shots.json` storyboard.
3. **Assemble the final cut** and generate subtitles.

The generation stage uses **MiniMax H3** (`Ref2Video`) through a ComfyUI workflow. A local
large language model splits the novel into a `shots.json` storyboard. Automatic TTS (Edge-TTS or
iFlytek), emotion-aware narration, subtitle embedding, and hardware-tiered batching are included.

The whole flow is driven from a small GUI window — no command line required.

---

## Features

- **Three-step GUI** (`启动流水线.bat`) with a live log and automatic opening of the output folder.
- **Automatic ComfyUI startup** — if ComfyUI is not running, it is launched and waited on before generation.
- **Batch generation** from `shots.json`, with automatic skipping of already-generated shots (resumable after interruption).
- **GPU temperature guard** — pauses before each shot at ≥88 °C and resumes at ≤75 °C; a longer machine-level guard is available for overheat protection.
- **Failure handling** — one automatic retry per shot, timeouts call `/interrupt`.
- **Batch protection** — limits how many shots are queued at once to avoid VRAM exhaustion.
- **Character consistency** — a shared reference image plus `<Picture 1>` anchors; a face guard rewrites overly wide framings.
- **Automatic TTS** with per-sentence synthesis, emotion mapping, pause control, sidechain ducking and loudness normalization (Edge-TTS default; iFlytek optional).
- **Assembly and subtitles** — concat, `.srt` generation, optional burned-in subtitles, and optional sharpening / 2× upscaling.
- **Hardware tiers** — four profiles plus a GUI dropdown and a VRAM/GPU detector.

> **Performance note:** the only measured result is a single ~5-second shot on **RX 7900 XT 20G**:
> roughly 2.5–3 minutes per shot at 768×512, 4 steps, ~18.3–18.6 GB VRAM used (leaving 2–3 GB).
> Other hardware is **not** measured; treat all other numbers as unverified.

---

## Variant: AMD vs NVIDIA

| | **AMD variant (RDNA3)** | **NVIDIA variant** |
|---|---|---|
| Positioning | Full pipeline; the actively optimized variant | **Infrastructure only** |
| RDNA3 FlashAttention (FA) | Yes (gfx1100), verified on 7900 XT | Not available |
| SLA (sparse attention, ROCm node) | Available, off by default; verified on 7900 XT only (FA) | Not available |
| Optimization / performance | AMD multi-GPU compatibility is developed here | **No optimization or performance testing; no frame-rate or VRAM promise** |
| Recommended profile | `rdna3_high` / `rdna3_mid` / `rdna3_low` | `nvidia_infra` |

**Clear boundaries for NVIDIA:**

- NVIDIA GPUs keep only the infrastructure capabilities: model loading, batch scheduling, disk and
  temperature protection, and assembly/subtitles.
- FA and SLA are AMD-only. The NVIDIA variant disables them by default and does **not** promise any
  performance, stability, or VRAM outcome. Multi-GPU compatibility work is only done on the AMD side.
- "It runs" on an NVIDIA card does **not** mean it performs well. All NVIDIA results are `[not verified]`.

> FA and SLA nodes that are not registered are automatically disabled with a warning, so an
> unsupported configuration fails safely instead of submitting an unknown node.

---

## Requirements

**Hardware**

- A supported AMD RDNA3 GPU (see **Hardware profiles**) is required for the full experience.
- The pipeline is a VRAM-heavy, long-running workload; measure the profiles against your card.

**Software**

- **ComfyUI** — the inference runtime. Default endpoint: `http://127.0.0.1:8188`.
- **Python** (bundled or your own) — scripts are run with a Python interpreter.
- **ffmpeg** — required for assembly, subtitles and audio. Install either a system `ffmpeg` on
  `PATH` or the `imageio-ffmpeg` package. Burning subtitles requires an ffmpeg build with `libass`.
- **edge-tts** — required for the default TTS engine: `pip install edge-tts`.
- **websocket-client** — required for iFlytek TTS.
- **OpenCV / numpy / requests** — used by the face-check, image processing and HTTP helper modules.
- **A local LLM endpoint** — LM Studio (default `http://127.0.0.1:1234/v1`) or Ollama
  (`http://127.0.0.1:11434/v1`).

**Models (not distributed with this repository)**

All model weights are **not** included in the repository. You must download them yourself and place
them under your ComfyUI model directories. Model licenses are the user's responsibility — confirm
each model's license before use. See [`THIRD_PARTY_LICENSES.md`](../THIRD_PARTY_LICENSES.md).

---

## Hardware profiles

The pipeline ships four profiles in `profiles/*.json`, selectable via `config.json → hardware.profile`,
the GUI dropdown, or `run_batch.py --profile <name>`. Priority: **command line > profile > `config.json` default**.

| Profile | Target | FA | SLA | Batch limit (5s / short shot) | Status |
|---|---|---|---|---|---|
| `rdna3_high` | 7900 XTX 24G | On | On | 2 / 5 | `[not verified on hardware]` (SLA requires the node to exist) |
| `rdna3_mid` | 7900 XT 20G | On | Off | 2 / 5 | 7900 XT 20G **`[verified]`** (FA) |
| `rdna3_low` | 7900 GRE 16G / 7800 XT / 7700 XT / 7600 etc. ≤16G | Off | Off | 1 / 2 | `[not verified on hardware]`; safety-downgrade only |
| `nvidia_infra` | NVIDIA infrastructure | Off | Off | 2 / 5 | No performance testing done |

```powershell
# list profiles
python hw_profile.py --list

# show one profile
python hw_profile.py --show rdna3_mid

# conservative GPU / VRAM detection and a suggested profile (does not run the GPU)
python hw_profile.py --detect
```

- The low-VRAM tier only guarantees **safety-downgrade** behavior (FA/SLA off, smaller batches, lower
  frame warning threshold). It makes **no performance promise**, and 8 GB cards are not recommended
  for production.
- Non-measured models are listed as *tiered-compatible, not fully verified*; no performance, stability,
  or frame-rate promise is made for them.

---

## Quick start

### Easiest: double-click `启动流水线.bat`

A small window opens with three buttons for the three steps:

1. **Import a photo / generate a reference image from a description**
2. **Choose `shots.json` → start batch video generation**
3. **Assemble the cut and generate subtitles**

The window shows the live log and opens the output directory when finished.

**What it does automatically:**

- Starts ComfyUI and waits for readiness if it is not already running.
- Copies `shots.example.json` to `shots.json` if the latter is missing.
- Checks GPU temperature before each shot (pauses at ≥88 °C, resumes at ≤75 °C).
- Retries a failed shot once and interrupts on timeout.
- Skips already-generated shots so an interrupted run can continue.

Individual entry points:

- `1_生成参考图.bat` — drag a photo onto it to import; double-click without a photo to open the GUI.
- `2_批量生成视频.bat` — reads `shots.json` by default; drag a `shots.json` onto it to use another file.
- `3_拼接字幕.bat` — reads `shots.json` by default; drag a `shots.json` onto it to use another file.
- `0_启动ComfyUI.bat` — starts ComfyUI only.

### Command line

```powershell
cd C:\ComfyUI\ai\pipeline

# generate a character reference image
C:\ComfyUI\ai\python_embeded\python.exe make_character_ref.py --name hero --prompt "22-year-old Chinese woman, long black hair, pale blue silk hanfu with silver embroidery, full body, neutral expression, plain background, photorealistic"

# make sure ComfyUI is running (port 8188)
# then run the batch
C:\ComfyUI\ai\python_embeded\python.exe run_batch.py --shots shots.json

# assemble + subtitles
C:\ComfyUI\ai\python_embeded\python.exe assemble.py --shots shots.json --project demo_novel
```

Common `run_batch.py` options:

```powershell
run_batch.py --shots shots.json --start 2 --end 4    # run only shots 2..4
run_batch.py --shots shots.json --overwrite          # overwrite existing shots
run_batch.py --shots shots.json --dry-run --start 1 --end 1   # print the request, do not run
run_batch.py --shots shots.json --no-guard           # disable the temperature wait
run_batch.py --shots shots.json --profile rdna3_low  # use a hardware profile
```

Outputs:

```
output\novel\<project>\shot_001.mp4        generated shots
output\novel\<project>\<project>_draft.mp4 concatenated only
output\novel\<project>\<project>.srt       subtitles
output\novel\<project>\<project>_final.mp4 with embedded subtitles (toggleable)
```

To burn subtitles into the picture (re-encodes, slower):

```powershell
assemble.py --shots shots.json --burn
```

---

## Config

Configuration lives in `config.json` (a **placeholder template** in the open-source baseline).

- **Paths** — `comfy_root`, `paths.refs`, `paths.output`, `paths.logs` default to
  `C:\ComfyUI\ai\...`. **Change these to your actual install location.**
- **Endpoints** — `comfy_url` (default `http://127.0.0.1:8188`) and `llm.endpoints`
  (default `1234` and `11434`).
- **Generation** — `generation.width/height` (default 768×512), `steps` (4), `cfg` (1.0),
  `sampler`/`scheduler` (euler / simple), `fps` (24), `lora_strength` (1.0), `face_guard`,
  `rdna3fa`, and the `generation.sla` block.
- **Hardware** — `hardware.profile`, `hardware.backend`, batch limits and the frame warning threshold.
- **LLM** — `llm.model` (empty = endpoint default), `llm.temperature`, `llm.max_chars_per_call`,
  `llm.max_tokens`.
- **TTS** — `tts.engine` (`edge` by default), voice selections, volumes, pauses, sharpening, and the
  `tts.xfyun` / `tts.edge` blocks.

### Credentials

`config.json → tts.xfyun` contains **placeholder** values in the open-source baseline:

```json
"xfyun": {
  "app_id": "YOUR_APP_ID_HERE",
  "api_key": "YOUR_API_KEY_HERE",
  "api_secret": "YOUR_API_SECRET_HERE",
  "api": "v2"
}
```

Credentials are **not** distributed with the repository. Provide them yourself, either in a local
`config.json` (not committed) or through the environment variables
`XFYUN_APP_ID` / `XFYUN_API_KEY` / `XFYUN_API_SECRET`. With `api: "v2"` the available voices depend on
what your account has enabled; with `api: "super"` the "super-realistic" voices additionally require
enabling that service in the iFlytek console (until then the API returns `11200 licc limit`).

> **Security:** this pipeline only listens on the local loopback (ComfyUI `8188`, LM Studio `1234`,
> Ollama `11434`). Do not expose these ports to the public network. The launch scripts use
> `-ExecutionPolicy Bypass` so they can be double-clicked; in restricted environments prefer signed
> scripts or a restricted execution policy.

---

## Troubleshooting

Start with the **[FAQ](faq.md)**, which covers: startup order and port 8188, LM Studio/Ollama
connections, JSON truncation by `max_tokens`, batch-protection prompts, VRAM OOM, FA/SLA node
warnings, missing ffmpeg, missing edge-tts, silent TTS, missing subtitles, broken reference-image
faces, changing non-`C:\ComfyUI` paths, what NVIDIA cards can and cannot do, choosing a hardware
tier, where the logs are, and how to validate with 1–2 shots first.

Logs are written to `pipeline\logs\run_<project>_<timestamp>.log`, and are also shown live in the GUI.

---

## Files

```
pipeline/
  启动流水线.bat         three-step GUI launcher
  0_启动ComfyUI.bat     start ComfyUI only
  1_生成参考图.bat       reference image generation / import
  2_批量生成视频.bat     batch shot generation
  3_拼接字幕.bat         assembly + subtitles
  pipeline_gui.ps1       GUI implementation
  run_batch.py           batch generation driver
  assemble.py            assembly, subtitles, TTS, sharpening
  text_to_json.py        novel -> shots.json
  shots_io.py            shots.json loading and shapes
  hw_profile.py          hardware profile tool
  profiles/*.json        hardware tiers
  make_character_ref.py character reference image
  make_face_ref.py       crop a face reference
  check_faces.py         face quality scoring
  fix_framing.py         rewrite wide framings
  recut_shots.py         split storyboards into finer shots
  import_storyboard.py   normalize foreign storyboard JSON
  still_to_video.py      still image -> video
  upscale_video.py       2x Real-ESRGAN upscale
  restore_faces_detailer.py / face_swap_video.py   face repair utilities
  tts_xfyun.py           iFlytek TTS
  preview_tts.py         TTS preview
  config.json            configuration (placeholder template)
  llm_prompt_zh.example.txt  storyboard example template (copy to llm_prompt_zh.txt to customize)
  shots.example.json     example storyboard
```

> Some helper scripts (face repair, framing fix, upscale, storyboard import, etc.) are **command-line
> only** and are documented here rather than exposed through the GUI.

---

## License & credits

- **Project license:** MIT. See `LICENSE`. This license applies to this project's own code only and
  **does not cover third-party components or model weights**.
- **Third-party components:** ComfyUI, ffmpeg, imageio-ffmpeg, edge-tts, OpenCV, numpy,
  websocket-client and requests are used by this project. See
  [`THIRD_PARTY_LICENSES.md`](../THIRD_PARTY_LICENSES.md) for the list, purposes and license status.
- **Model weights:** **not distributed** with this repository. Model licenses are the user's
  responsibility to confirm; this project does not redistribute or license them.
- **Credits:** built on ComfyUI and the MiniMax H3 workflow; TTS uses Microsoft Edge-TTS and iFlytek.
