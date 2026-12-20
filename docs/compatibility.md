# 硬件兼容与分档（v2.0.0）

> 口径：**只有 AMD RX 7900 XT 20G（gfx1100）做过深度实测**；其余型号均为"分档兼容、未完全验证"，
> 只给显存规格与建议档位，**不承诺性能、稳定性或帧率**。档位名对应 `profiles/*.json`。

## 1. 分档矩阵

| 型号 | 显存 | gfx 目标 | FA（RDNA3 FlashAttention） | 建议档位 | 状态 |
|---|---|---|---|---|---|
| RX 7900 XTX | 24 GB | gfx1100 | 理论可用 | `rdna3_high`（FA+SLA） | 未实机验证 |
| RX 7900 XT | 20 GB | gfx1100 | 已实测可用（本地实测有改善，幅度随工作流变化） | `rdna3_mid`（FA 开、SLA 关） | **本机实测** |
| RX 7900 GRE | 16 GB | gfx1100 | 理论可用，需实测 | `rdna3_low`（安全降级，未验证） | 未实机验证 |
| RX 7800 XT | 16 GB | gfx1101 | 节点面向 gfx1100，未必可用 | `rdna3_low`（FA/SLA 关） | 未实机验证 |
| RX 7700 XT | 12 GB | gfx1101 | 同 gfx1101，风险同上 | `rdna3_low` | 未实机验证 |
| RX 7600 / 7600 XT | 8 GB | gfx1102 / gfx1030 | 不适用（7600 XT 为 RDNA2） | `rdna3_low`（不推荐生产） | 未实机验证 |
| RX 6900 XT / 6800 XT | 16/12 GB | gfx1030 | 不适用（非 RDNA3） | `rdna3_low` | 未实机验证 |
| NVIDIA RTX 系 | — | — | 不适用 | `nvidia_infra` | 仅基础设施，未做性能测试 |

## 2. 自动 / 手动选择

- 自动：`python hw_profile.py --detect`（WMI 型号 + 注册表显存，保守匹配；D4 补 ROCm 版本）。
- 手动：`config.json → hardware.profile = rdna3_high|rdna3_mid|rdna3_low|nvidia_infra`。
- 临时覆盖：`python run_batch.py --profile rdna3_low ...`。
- 优先级：**命令行 > 档位文件 > config 默认值**。

## 3. 低显存安全边界

- 低档只做安全降级：关 FA/SLA、批次 1（5s 镜）/2（短镜）、帧数告警阈值 120。
- 8G 卡加载 int8 H3 + 32B CLIP + 双 VAE 即高风险，**不推荐生产**；12~16G 需实测。
- 显存不足时先降分辨率/关 FA/SLA/缩短单镜；`--reserve-vram` 与 `--cache-ram` 属启动器参数，不在仓库内。
- FA 节点未注册会自动关闭；SLA 节点未注册也会自动关闭（D2 已补）。

## 4. N 卡边界

- N 卡版只保基础设施（模型加载/批次/磁盘与温控保护/拼接），不含 AMD 专属加速，不做优化与性能测试承诺。
- 多显卡兼容优化只在 A 卡版推进。

## 5. 待实机验证清单（D7-D8）

- 7900XTX：FA + SLA 稳定性。
- 长镜头：7900 XT 已实测 192 帧（8s，165s/1.36MB）、243 帧（10.1s，216s/1.59MB）与 294 帧（12.2s，345s/2.00MB）成功，均无 OOM（FA 开，2026-12-18/19/20）。
- 7900 GRE / 7800 XT / 7700 XT：模型加载峰值、VAE 解码峰值、单镜最长可行时长。
- 7600 级：是否只能跑基础设施、是否需要强制 512 级分辨率。
- NVIDIA：仅验证"能跑通"，不出性能结论。
