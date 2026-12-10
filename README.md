<img width="995" height="964" alt="3af31eb5-49c3-4154-b911-6c6d95bccd88" src="https://github.com/user-attachments/assets/66010d06-080b-412c-a1fb-adf87d85c42b" />

> ⚠️ **严正声明**：
> 本项目完全免费开源，严禁任何人将本项目代码打包进行商业售卖！如需商业授权或代部署服务，请认准原作者 **B站：弑神者十香，github：canglongfei**。

# 小说转短剧全自动流水线 (AMD 7900XT 专属优化版)

优化与整合：B站：弑神者十香，github：canglongfei

本项目是一套面向 AMD 7900XT 显存环境优化的「小说转短剧」全自动流水线，覆盖从小说文本到参考图生成、批量镜头视频生成、自动配音、字幕拼接与成片输出的完整流程，开箱即用、无需手敲命令。

## 快速开始

1. 将本目录放到你的工作目录（默认路径与各步骤细节见 [README_中文.md](README_中文.md)）。
2. 双击 `启动流水线.bat`，在弹出的小窗口里按三个按钮依次完成：**导入/生成参考图 → 选择 `shots.json` 批量生成视频 → 拼接成片并生成字幕**。
3. 窗口会显示实时日志，跑完自动打开输出目录。

## 完整中文文档

分镜 JSON 编写、节点配置、自动配音、人脸保护、超分锐化、过热保护等详细说明，请查看 [README_中文.md](README_中文.md)。

## 开源许可

本项目基于 MIT License 开源，详见 [LICENSE](LICENSE)。

---

作者：**B站：弑神者十香，github：canglongfei**

GitHub：https://github.com/canglongfei/Novel2Drama-AMD
---

## ✨ 核心特性 (Features)
- 🚀 **A卡满血复活**：底层深度支持 `SLA 稀疏加速` 与 `RDNA3 Flash Attention`，7900XT 系列实测跑图速度大幅提升。
- 🔗 **全自动流水线**：一键打通小说拆解、参考图生成、批量镜头生成、自动配音与字幕。
- 🛡️ **温控守护**：内置 TempGuard 硬件监控，温度过高自动挂起，防止跑图死机。

## ⚠️ 避坑指南 (Notes)
- **模型准备**：请自行准备好 `config.json` 中所列的模型文件（如 MiniMax-H3、Qwen 等）。
- **路径修改**：下载后，请务必用记事本打开 `config.json`，把里面的绝对路径改成你电脑上真实的 ComfyUI 路径。
- **API 密钥**：TTS 语音部分（如讯飞）需自行在 `config.json` 中填入你自己的 `APP_ID` 与 `API_KEY`。

## 💬 交流与进阶 (Community & Services)
- 如果你在配置中遇到问题，或者想探讨 **红果短剧变现**，欢迎在 Issues 中提问。
- *(注：如果需要我独家调优的高级 ComfyUI 工作流，或提供保姆级代部署/陪跑服务，请通过 B站私信联系我。)*

⚠️ 杀毒软件误报说明：
由于本项目使用 PowerShell 和 Python 深度控制系统，且包含后台温控和 API 调用，火绒、360 等杀毒软件大概率会误报。
本代码完全开源（可自行审查），纯本地运行，不收集任何隐私。如果被拦截，请将该文件夹添加至杀毒软件的白名单/信任区，或暂时关闭杀毒软件即可正常使用。

**Solemn Statement:** This project is completely free and open-source. Packaging this project's code for commercial sale is strictly prohibited! If you require commercial licensing or paid deployment services, please only contact the original author: Bilibili — 弑神者十香 (Slayer-of-Gods Shixiang), GitHub — canglongfei.

---

# Novel-to-Short-Drama Fully Automated Pipeline (Exclusive Optimization for AMD 7900XT)

Optimized & integrated by: Bilibili — 弑神者十香, GitHub — canglongfei

This project is a "novel-to-short-drama" fully automated pipeline optimized specifically for AMD 7900XT-class VRAM environments. It covers the complete workflow from novel text to reference image generation, batch shot video generation, automatic voice-over (dubbing), subtitle merging, and final output — ready out of the box, with no manual command-line work required.

## Quick Start

1. Place this directory into your working directory (for default paths and details on each step, see `README_中文.md`).
2. Double-click **启动流水线.bat** (`Launch Pipeline.bat`), then complete three steps in order using the buttons that pop up: Import/Generate reference images → Select `shots.json` for batch video generation → Merge into final cut and generate subtitles.
3. The window displays real-time logs; once finished, it automatically opens the output directory.

## Full Chinese Documentation

For detailed instructions on writing shot JSON files, node configuration, automatic dubbing, face protection, super-resolution/sharpening, overheat protection, etc., please see `README_中文.md`.

## Open Source License

This project is open-sourced under the **MIT License**. See `LICENSE` for details.
Author: Bilibili — 弑神者十香, GitHub — canglongfei
GitHub: https://github.com/canglongfei/Novel2Drama-AMD

---

## ✨ Core Features

- 🚀 **Full Power Restored on AMD GPUs:** Deep low-level support for SLA (Sparse Linear Attention) acceleration and RDNA3 Flash Attention — measured image generation speeds on the 7900XT series are significantly improved.
- 🔗 **Fully Automated Pipeline:** One click links novel breakdown, reference image generation, batch shot generation, automatic dubbing, and subtitles together.
- 🛡️ **Thermal Protection:** Built-in TempGuard hardware monitoring automatically suspends tasks when temperatures get too high, preventing crashes during generation.

## ⚠️ Pitfall Avoidance Guide (Notes)

- **Model Preparation:** Please prepare the model files listed in `config.json` yourself (e.g., MiniMax-H3, Qwen, etc.).
- **Path Modification:** After downloading, be sure to open `config.json` with Notepad and change the absolute paths inside to your actual ComfyUI paths on your own computer.
- **API Keys:** For the TTS voice portion (e.g., iFLYTEK/Xunfei), you must fill in your own `APP_ID` and `API_KEY` in `config.json`.

## 💬 Community & Services

If you run into configuration problems, or would like to discuss monetizing via Hongguo Short Dramas, feel free to ask questions in Issues.
(Note: If you need my exclusive tuned advanced ComfyUI workflows, or a hands-on guided deployment/mentoring service, please contact me via Bilibili private message.)

---

## ⚠️ Antivirus False-Positive Notice

Because this project uses PowerShell and Python for deep system control, and includes background thermal management and API calls, antivirus software such as Huorong (火绒) or 360 will very likely flag it as a false positive.
This code is fully open-source (you can audit it yourself), runs purely locally, and collects no privacy data whatsoever. If it gets blocked, simply add the folder to your antivirus whitelist/trust zone, or temporarily disable your antivirus software to use it normally.
