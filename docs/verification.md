# 发布包校验

> v2.0.1 的发布包 SHA256 以 GitHub Release 页面显示的 digest 为准（发布后在此补充）。

## v2.0.0 资产

| 资产 | 大小 | SHA256 |
|---|---|---|
| `Novel2Drama-AMD-v2.0.0.zip` | 185692 B | `732F9D820586384C9330471D49526E83CCD2759A92D1BF2CBC4464767EBC920D` |

> NVIDIA 版（独立仓库）的 `Novel2Drama-NVIDIA-Infra-v2.0.0.zip`：185852 B，SHA256 `AE5964A24CF88E8AF49BC1E5434E8BE067278CC7F2BBB73133509F34BE050C8D`。

## 本地校验

```powershell
Get-FileHash .\Novel2Drama-AMD-v2.0.0.zip -Algorithm SHA256
# 或
certutil -hashfile .\Novel2Drama-AMD-v2.0.0.zip SHA256
```

解压后可再跑离线自检（不需要 GPU/ComfyUI）：

```powershell
python -m unittest discover -s tests -v
```

> 校验值只对应 v2.0.0 的发布包；仓库后续提交不会改变已发布资产。若下载的哈希不一致，请重新下载并核对来源。
