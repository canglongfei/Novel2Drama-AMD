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



