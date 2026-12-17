# Novel2Drama Pipeline — AI Short-Drama Pipeline for ComfyUI

> Open-source **baseline snapshot** (2026-12-17). Full bilingual documentation is scheduled for a
> later milestone; this file is a short orientation stub.

Novel2Drama turns a Chinese novel chapter into a short vertical drama:
LLM storyboard → ComfyUI (MiniMax H3) video shots → TTS voice-over → subtitles → final cut.

## Variant

**AMD edition** (RDNA3 / gfx1100 optimizations included; only RX 7900 XT 20 GB verified).

## Requirements

- Windows 10/11, PowerShell 5.1
- ComfyUI portable layout (default `C:\ComfyUI\ai\...`, edit `config.json` / scripts for yours)
- Python 3.10+, ffmpeg on PATH
- An LLM endpoint (LM Studio / Ollama, OpenAI-compatible) for storyboard conversion
- ComfyUI models referenced in `config.json` (H3 / RealVisXL); weights are NOT bundled

## Quick start

1. Put this folder next to your ComfyUI portable root (`<ComfyUI>/ai/pipeline`).
2. Edit `config.json`: `comfy_root`, `paths`, `llm.endpoints`; fill TTS credentials or use Edge-TTS.
3. Double-click `启动流水线_V2.bat` → `[1]` to open the GUI.
4. Import refs → split novel → convert to JSON → batch generate → assemble.

## Files

| File | Purpose |
|---|---|
| `pipeline_gui.ps1` | PowerShell 5.1 GUI (main entry) |
| `run_batch.py` | Batch shot generation through ComfyUI HTTP API |
| `text_to_json.py` | Novel text → storyboard JSON via local LLM |
| `split_novel.py` | Split a long novel into chapter-sized parts |
| `assemble.py` | Concat shots, TTS, subtitles, mixdown |
| `tts_xfyun.py` / `preview_tts.py` | iFlytek TTS client / voice preview |
| `brand_guard.py` / `build_integrity.py` | Author watermark + SHA256 integrity check |

## License & credits

MIT — see `LICENSE`. Credits: 弑神者十香 (Bilibili) / canglongfei (GitHub).
Third-party components (ComfyUI GPL-3.0, models, ffmpeg, Edge-TTS) keep their own licenses.
