# Changelog

## v2.0.1（2026-12-18）

- 提示词模板改名为 `llm_prompt_zh.example.txt`（复制为 `llm_prompt_zh.txt` 后可自定义）
- 移除 GUI `Get-ComfyBat` 重复冗余行
- 新增 GitHub Actions 离线测试 CI、CONTRIBUTING、SECURITY、PR 模板、发布包校验文档
- README 增加 CI badge 与“反馈与贡献”入口；版本号统一为 v2.0.1
- 修复非中文 Windows 控制台下 brand_guard/build_integrity 中文输出崩溃（CI）
- 7900 XT 长镜头实测：192 帧（8s，FA 开）成功，165s / 1.36MB，无 OOM

## v2.0.0（2026-12-18）

首个开源收口版本：脱敏基线 + 测试 harness + 硬件分档 + 文档。

### 新增

- `profiles/` 四档硬件配置（`rdna3_high/mid/low`、`nvidia_infra`）与 `hw_profile.py --detect`
- GUI「硬件档位」下拉，联动 FA/SLA 与批次保护
- `docs/`：FAQ、配置参考、兼容矩阵、发布说明、英文 README
- `THIRD_PARTY_LICENSES.md`、Issue 模板；69 项离线测试（无 GPU）
- `--profile` 命令行覆盖；SLA 节点缺失自动降级

### 变更

- 开源包移除真实凭据、机器指纹、授权/混淆工具与个人路径
- 运行时不再自动联网安装依赖；ffmpeg 缺失给出明确提示
- 档位口径：`rdna3_mid` 仅 7900 XT 20G；7900 GRE 16G 归 `rdna3_low`（未实机验证）

### 文档

- 明确验证边界：仅 7900 XT 20G 深度实测；其余型号 `[未实机验证]`；N 卡只保基础设施

## v2.0.2（预发布候选，计划 2026-12-26）

- 1K 界面底部裁切修复（窗口基准 1060→1100；底部标签缩短/适配）
- 243 帧长镜头（10.1s，216s/1.59MB，无 OOM，FA 开）数据纳入文档
- GitHub/魔搭/HF/展示站互链；CI/文档收口

## Unreleased

- QW-7：新增 `config_check.py`（必需键/类型/枚举/路径校验，CLI + 4 项测试；测试总数 69）

- QW-10：`assemble.py` 配置改为惰性加载并支持 `--config`，缺配置给中文提示（测试 69 项）

- QW-2/QW-3/QW-5：GPU 过热等待上限；超时后等 ComfyUI 队列清空再重试；产物按 nonce 精确匹配并跳过 0 字节半成品

- QW-1/QW-4：dry-run 不再要求参考图存在且遍历全部镜头；缺参考图给可读中文错误；磁盘检测失败显式告警（不再静默跳过）

- 新增 `plugin_loader.py` + `plugins/` 插件基座（manifest/许可校验、hook、默认不加载；4 项测试，总 63）

- 新增 `doctor.py` 一键环境自检（Python/配置/端口/ffmpeg/磁盘/档位；离线 4 项测试）

- 1K 界面底部裁切修复：窗口基准高度 1060→1100，底部标签文本缩短/适配（最底部状态条不再被挤出）

- 长镜头扩展验证：243 帧（10.1s）216s/1.59MB、294 帧（12.2s）345s/2.00MB，均无 OOM（7900 XT，FA 开，2026-12-19/20）

- 增加 GitHub Actions 离线测试 CI
- 增加 CONTRIBUTING / SECURITY / PR 模板 / 发布包校验说明
