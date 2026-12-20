# Novel2Drama-AMD

[![CI](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml/badge.svg?branch=v2.0)](https://github.com/canglongfei/Novel2Drama-AMD/actions/workflows/ci.yml)

**A local ComfyUI pipeline that turns a novel into a short-drama video, driven by MiniMax H3.**

**Version: v2.0.1 (released) · v2.0.2 pre-release candidate, planned for 2026-12-26.**

> **Open-source baseline.** Credentials in `config.json` are placeholders (`YOUR_*`), and the
> default paths follow a ComfyUI portable layout (`C:\ComfyUI\ai\...`) — change them to match your
> local installation. **The only hardware with deep, real-machine testing is AMD RX 7900 XT 20G
> (gfx1100).** Other 7000-series cards are *tiered-compatible, not fully verified*. The NVIDIA
> variant provides infrastructure only and makes **no performance promises**.

## Links

| Resource | URL |
|---|---|
| Showcase site (prompt cards / gallery / RAG Q&A) | <https://novel2drama-amd-prompts.pages.dev> |
| Source (AMD, RDNA3) | <https://github.com/canglongfei/Novel2Drama-AMD> |
| Source (NVIDIA, infrastructure) | <https://github.com/canglongfei/Novel2Drama-NVIDIA-Infra> |
| ModelScope | <https://modelscope.cn/models/canglongfei/Novel2Drama-AMD> |
| Hugging Face (AMD) | <https://huggingface.co/kingcanglong/Novel2Drama-AMD> |
| Hugging Face (NVIDIA Infra) | <https://huggingface.co/kingcanglong/Novel2Drama-NVIDIA-Infra> |

The showcase site is in Chinese and ships three parts: a **prompt quick-reference card**, a
**works gallery**, and **on-site RAG Q&A**. It currently reflects v2.0.x content; the GitHub
Release is the source of truth for version and assets.

---

## Overview

Novel2Drama converts a novel into a short video in three steps:

1. **Prepare a character reference image** — from a photo, or generated from a description.
2. **Generate shots in batch** from a `shots.json` storyboard.
3. **Assemble the final cut** and generate subtitles.

Generation uses **MiniMax H3** (`Ref2Video`) through a ComfyUI workflow. A local large language
model splits the novel into a `shots.json` storyboard. Automatic TTS (Edge-TTS or iFlytek),
emotion-aware narration, subtitle embedding, and hardware-tiered batching are included.

The whole flow runs from a small GUI window — no command line required. The project has been
refined through **15E (1.5 billion) tokens iterated**.

> **Prerequisite:** this is a *local* pipeline, not a hosted web service. You need ComfyUI and a
> local LLM endpoint running on your machine.

---

## Features

- **Three-step GUI** (`启动流水线.bat` / `启动流水线_V2.bat`) with a live log and automatic opening
  of the output folder.
- **Automatic ComfyUI startup** — if ComfyUI is not running, it is launched and waited on before
  generation.
- **Batch generation** from `shots.json`, with automatic skipping of already-generated shots so an
  interrupted run can resume.
- **GPU temperature guard** — pauses before each shot at ≥88 °C and resumes at ≤75 °C; a longer
  machine-level guard is available for overheat protection.
- **Failure handling** — one automatic retry per shot; timeouts call `/interrupt`.
- **Batch protection** — limits how many shots are queued at once to avoid VRAM exhaustion.
- **Character consistency** — a shared reference image plus `<Picture 1>` anchors; a face guard
  rewrites overly wide framings.
- **Multi-reference images** — import several character references to keep a protagonist consistent.
- **Long-novel splitting** — `split_novel.py` slices long text by `llm.max_chars_per_call` and merges
  the result, avoiding single-call truncation on long stories.
- **Automatic TTS** with per-sentence synthesis, emotion mapping, pause control, sidechain ducking
  and loudness normalization (Edge-TTS default; iFlytek optional).
- **Assembly and subtitles** — concat, `.srt` generation, optional burned-in subtitles, and
  optional sharpening / 2× upscaling.
- **Hardware tiers** — four profiles plus a GUI dropdown and a conservative VRAM/GPU detector.
- **Offline self-tests** — 65 tests that run without a GPU or ComfyUI, wired into CI.

> **Performance note:** the only measured result is on **RX 7900 XT 20G** — a roughly 5-second
> shot at 768×512, 4 steps, in about 2.5–3 minutes, using ~18.3–18.6 GB VRAM (leaving 2–3 GB).
> Long shots also passed on this card: 192 frames (8 s) at 165 s / 1.36 MB, 243 frames
> (10.1 s) at 216 s / 1.59 MB, and 294 frames (12.2 s) at 345 s / 2.00 MB, FA enabled, no OOM.
> **No other hardware is measured**; treat every
> other number as unverified.

---

## Hardware profiles

The pipeline ships four profiles in `profiles/*.json`, selectable via `config.json →
hardware.profile`, the GUI dropdown, or `run_batch.py --profile <name>`.
Priority: **command line > profile > `config.json` default**.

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

- The low-VRAM tier only guarantees **safety-downgrade** behavior (FA/SLA off, smaller batches,
  lower frame warning threshold). It makes **no performance promise**, and 8 GB cards are not
  recommended for production.
- Non-measured models are listed as *tiered-compatible, not fully verified*; no performance,
  stability, or frame-rate promise is made for them.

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

# make sure ComfyUI is running (port 8188), then run the batch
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
run_batch.py --shots shots.json --profile rdna3_low   # use a hardware profile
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

## Requirements

**Hardware**

- A supported AMD RDNA3 GPU (see **Hardware profiles**) is needed for the full experience.
- This is a VRAM-heavy, long-running workload; measure the profiles against your own card.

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

All model weights are **not** included. Download them yourself and place them under your ComfyUI
model directories. Model licenses are the user's responsibility — confirm each license before use.
See [`THIRD_PARTY_LICENSES.md`](../THIRD_PARTY_LICENSES.md).

---

## Config

Configuration lives in `config.json`, which is a **placeholder template** in the open-source
baseline.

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
`XFYUN_APP_ID` / `XFYUN_API_KEY` / `XFYUN_API_SECRET`. With `api: "v2"` the available voices depend
on what your account has enabled; with `api: "super"` the "super-realistic" voices additionally
require enabling that service in the iFlytek console (until then the API returns `11200 licc limit`).

> **Security:** this pipeline only listens on the local loopback (ComfyUI `8188`, LM Studio `1234`,
> Ollama `11434`). Do not expose these ports to the public network. The launch scripts use
> `-ExecutionPolicy Bypass` so they can be double-clicked; in restricted environments prefer signed
> scripts or a restricted execution policy. The open-source build does not auto-install dependencies
> at runtime — missing packages raise a clear error instead.

---

## Troubleshooting

Start with the **[FAQ](faq.md)** (Chinese). Its short English summary:

- **Startup order:** start ComfyUI first and wait for port `8188` before generating. If it is
  slow to respond, check `comfy_url` and confirm the port is not occupied or exposed publicly.
- **Local LLM:** confirm LM Studio (`1234`) or Ollama (`11434`) is listening, and that
  `llm.endpoints` matches the real port. An empty `llm.model` uses whatever the endpoint has loaded.
- **Truncated JSON:** long novels can exceed a single call's token budget. Split the text
  (`split_novel.py`) or reduce `llm.max_chars_per_call`; a larger `llm.max_tokens` is bounded by
  your model's context and VRAM.
- **Batch protection:** if the run stops with a batch-limit prompt, run in chunks
  (`--start N --end M`) rather than disabling the guard.
- **VRAM OOM:** lower the profile/resolution, shorten shots, and keep FA/SLA off on low-VRAM tiers;
  resume from a failed shot with `--start <shot number>`.
- **FA/SLA warnings:** these RDNA3-specific nodes auto-disable with a warning when not registered.
  They are AMD-only; keep them off on NVIDIA and low-tier profiles.
- **Missing ffmpeg / edge-tts:** the project no longer auto-installs at runtime. Install
  `imageio-ffmpeg` or a system ffmpeg, and `pip install edge-tts`, then re-run.
- **Silent TTS / missing subtitles:** check that `shots.json` contains `dialogue` / `narration`
  fields; convert foreign storyboards with `import_storyboard.py`.
- **Broken reference faces:** switch to a closer shot, keep one shared reference image, use the
  `<Picture 1>` anchor, and re-run a single shot with a new seed.
- **Non-`C:\ComfyUI` paths:** edit `config.json` (`comfy_root`, `paths.*`) and your launch scripts.
- **NVIDIA cards:** expect infrastructure only — model loading, batching, disk/temperature
  protection and assembly. There is **no performance promise**.

Logs are written to `pipeline\logs\run_<project>_<timestamp>.log` and are also shown live in the GUI.

---

## NVIDIA boundary

- The NVIDIA variant keeps **only infrastructure**: model loading, batch scheduling, disk and
  temperature protection, and assembly/subtitles.
- **FA (RDNA3 FlashAttention) and SLA are AMD-only.** The NVIDIA variant disables them by default
  and does **not** promise any performance, stability, or VRAM outcome.
- **"It runs" on an NVIDIA card does not mean it performs well.** All NVIDIA results are
  `[not verified]`.

FA and SLA nodes that are not registered are automatically disabled with a warning, so an
unsupported configuration fails safely instead of submitting an unknown node.

---

## Files

```
pipeline/
  启动流水线.bat         three-step GUI launcher
  启动流水线_V2.bat     V2 GUI launcher
  0_启动ComfyUI.bat     start ComfyUI only
  1_生成参考图.bat       reference image generation / import
  2_批量生成视频.bat     batch shot generation
  3_拼接字幕.bat         assembly + subtitles
  pipeline_gui.ps1       GUI implementation
  run_batch.py           batch generation driver
  split_novel.py         long-novel splitting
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

> Some helper scripts (face repair, framing fix, upscale, storyboard import, etc.) are
> **command-line only** and are documented here rather than exposed through the GUI.

---

## Version notes

- **v2.0.1 (released):** prompt template renamed to `llm_prompt_zh.example.txt`; added an offline
  GitHub Actions test suite (65 tests, no GPU/ComfyUI needed); added `CONTRIBUTING.md`,
  `SECURITY.md`, `CHANGELOG.md`, PR templates and `docs/verification.md`; version pinned to v2.0.1;
  fixed a non-Chinese Windows console crash caused by Chinese output in `brand_guard.py` /
  `build_integrity.py`.
- **v2.0.2 (pre-release candidate, planned 2026-12-26):** 192/243/294-frame long-shot test data folded into
  the release notes (192 frames 8s 165s/1.36MB, 243 frames 10.1s 216s/1.59MB, 294 frames 12.2s 345s/2.00MB; FA on, no OOM on 7900 XT 20G); fixed a
  GUI bottom-crop at 1K resolution (base window height 1060 → 1100); showcase site and Hugging Face
  mirror cross-linked; CI and documentation tidied.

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
  Author: Bilibili 「弑神者十香」 · GitHub `canglongfei`.
