# 作者：B站：弑神者十香  |  github：canglongfei  |  版本 V2.0.0
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

# 进程挂起/恢复（用于暂停按钮，与 TempGuard 用的是同一套 ntdll 接口）
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class NativeProc {
  [DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr h);
  [DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr h);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr OpenProcess(int access, bool inherit, int pid);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool CloseHandle(IntPtr h);
}
"@

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path $Root '..\python_embeded\python.exe'
if (-not (Test-Path $Py)) { $Py = $env:COMFYUI_PYTHON }
if (-not $Py) { $Py = 'python' }
$ShotsDefault = Join-Path $Root 'shots.json'
$OutRoot = if ($env:NOVEL_OUTPUT) { $env:NOVEL_OUTPUT } else { Join-Path $Root '..\ComfyUI\output\novel' }
$GuardDir = if ($env:TEMP_GUARD_DIR) { $env:TEMP_GUARD_DIR } else { Join-Path $Root '..\TempGuard' }
$GuardState = Join-Path $GuardDir 'temps.json'
$script:LastTempRead = [datetime]::MinValue
$script:LastGuardTry = [datetime]::MinValue

$script:Proc = $null
$script:OutFile = $null
$script:ErrFile = $null
$script:CodeFile = $null
$script:ReadOut = 0
$script:ReadErr = 0
$script:BatchTotal = 0
$script:BatchOutDir = $null
$script:Paused = $false
$script:Timer = New-Object System.Windows.Forms.Timer
$script:Timer.Interval = 800

$Form = New-Object System.Windows.Forms.Form
$Form.Text = '小说转短剧流水线 V2'
$Form.Size = New-Object System.Drawing.Size(1100, 1130)
$Form.MinimumSize = New-Object System.Drawing.Size(1000, 860)
$Form.StartPosition = 'CenterScreen'
$Form.AutoScroll = $true
$Form.AutoScrollMinSize = New-Object System.Drawing.Size(1100, 1130)
$Form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10.5)
$Form.BackColor = [System.Drawing.Color]::FromArgb(243, 245, 250)

# 统一的按钮美化：主操作=强调蓝白字，次要=浅灰，Flat 扁平风格
function Set-BtnStyle([System.Windows.Forms.Button]$b, $Bg = $null, [switch]$Primary) {
    $b.FlatStyle = 'Flat'
    $b.FlatAppearance.BorderColor = [System.Drawing.Color]::FromArgb(176, 190, 208)
    $b.FlatAppearance.BorderSize = 1
    $b.Padding = New-Object System.Windows.Forms.Padding(12, 4, 12, 4)
    if ($Primary) {
        $b.BackColor = [System.Drawing.Color]::FromArgb(37, 99, 235)
        $b.ForeColor = [System.Drawing.Color]::White
    } elseif ($null -ne $Bg) {
        $b.BackColor = $Bg
        $b.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
    } else {
        $b.BackColor = [System.Drawing.Color]::FromArgb(241, 245, 249)
        $b.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
    }
    $b.Cursor = [System.Windows.Forms.Cursors]::Hand
}

# 全局中文提示
$Tip = New-Object System.Windows.Forms.ToolTip
$Tip.AutoPopDelay = 5000

# ---- 顶部 Header 区（0~78）：深蓝渐变底 + 白色大标题 + 右下角署名 ----
$Header = New-Object System.Windows.Forms.Panel
$Header.Dock = 'Top'
$Header.Height = 46
$Header.BackColor = [System.Drawing.Color]::FromArgb(30, 58, 138)
$hbmp = New-Object System.Drawing.Bitmap(1100, 46)
$hg = [System.Drawing.Graphics]::FromImage($hbmp)
$hg.SmoothingMode = 'AntiAlias'
$hbr = New-Object System.Drawing.Drawing2D.LinearGradientBrush((New-Object System.Drawing.Point(0, 0)), (New-Object System.Drawing.Point(0, 46)), [System.Drawing.Color]::FromArgb(30, 58, 138), [System.Drawing.Color]::FromArgb(37, 99, 235))
$hg.FillRectangle($hbr, 0, 0, 1100, 46)
$hg.Dispose()
$hbr.Dispose()
$Header.BackgroundImage = $hbmp
$Header.BackgroundImageLayout = 'Stretch'
$Form.Controls.Add($Header)

$Title = New-Object System.Windows.Forms.Label
$Title.Text = '小说 → 短剧 全自动流水线 V2'
$Title.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 15, [System.Drawing.FontStyle]::Bold)
$Title.ForeColor = [System.Drawing.Color]::White
$Title.Location = New-Object System.Drawing.Point(24, 6)
$Title.Size = New-Object System.Drawing.Size(380, 34)
$Title.TextAlign = 'MiddleLeft'
$Header.Controls.Add($Title)
$Tip.SetToolTip($Title, '小说转短剧全自动流水线主界面（V2）。')

# ---- 界面缩放（Header 中间，深蓝底上的浅色控件）----
$LblScale = New-Object System.Windows.Forms.Label
$LblScale.Text = '缩放：'
$LblScale.Location = New-Object System.Drawing.Point(430, 10)
$LblScale.Size = New-Object System.Drawing.Size(78, 26)
$LblScale.TextAlign = 'MiddleLeft'
$LblScale.ForeColor = [System.Drawing.Color]::FromArgb(219, 234, 254)
$Header.Controls.Add($LblScale)
$Tip.SetToolTip($LblScale, '界面缩放：选择整体界面按屏幕比例缩放（1K=90%，2K=115%，4K=135%）。')

$CmbUiScale = New-Object System.Windows.Forms.ComboBox
$CmbUiScale.Location = New-Object System.Drawing.Point(516, 8)
$CmbUiScale.Size = New-Object System.Drawing.Size(150, 28)
$CmbUiScale.DropDownStyle = 'DropDownList'
[void]$CmbUiScale.Items.Add('1K')
[void]$CmbUiScale.Items.Add('2K')
[void]$CmbUiScale.Items.Add('4K')
$CmbUiScale.SelectedIndex = 0
$CmbUiScale.BackColor = [System.Drawing.Color]::FromArgb(219, 234, 254)
$CmbUiScale.ForeColor = [System.Drawing.Color]::FromArgb(30, 58, 138)
$Header.Controls.Add($CmbUiScale)
$Tip.SetToolTip($CmbUiScale, '按屏幕比例缩放界面：1K=90%，2K=115%，4K=135%；启动时也会自动按屏幕选择。')
$CmbUiScale.Add_SelectedIndexChanged({
    if ($script:UiScaleApplying) { return }
    $p = [string]$CmbUiScale.Items[$CmbUiScale.SelectedIndex]
    if ($p -in @('1K','2K','4K')) { Apply-UiScale $p }
})

# ---- V2 署名（Header 右端）----
$Credits = New-Object System.Windows.Forms.Label
$Credits.Text = 'B站：弑神者十香 · github：canglongfei'
$Credits.Location = New-Object System.Drawing.Point(776, 10)
$Credits.Size = New-Object System.Drawing.Size(300, 26)
$Credits.TextAlign = 'MiddleRight'
$Credits.ForeColor = [System.Drawing.Color]::FromArgb(219, 234, 254)
$Credits.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9)
$Credits.AutoEllipsis = $true
$Header.Controls.Add($Credits)
$Tip.SetToolTip($Credits, '作者署名：B站 弑神者十香 / github canglongfei。')

# ---------------- character reference ----------------
$G1 = New-Object System.Windows.Forms.GroupBox
$G1.Text = '① 角色参考图（可导入多张：女主 hero.png + 男主 hero2.png）'
$G1.Location = New-Object System.Drawing.Point(20, 80)
$G1.Size = New-Object System.Drawing.Size(1060, 150)
$G1.BackColor = [System.Drawing.Color]::White
$G1.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
$Form.Controls.Add($G1)

# 组标题旁的问号提示
$Q1 = New-Object System.Windows.Forms.Label
$Q1.Text = '?'
$Q1.Location = New-Object System.Drawing.Point(1035, 5)
$Q1.Size = New-Object System.Drawing.Size(15, 15)
$Q1.TextAlign = 'MiddleCenter'
$Q1.BackColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$Q1.ForeColor = [System.Drawing.Color]::FromArgb(75, 85, 99)
$Q1.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9, [System.Drawing.FontStyle]::Bold)
$Q1.BorderStyle = 'FixedSingle'
$G1.Controls.Add($Q1)
$Tip.SetToolTip($Q1, '① 角色参考图：准备女主/男主参考图，可导入已有照片，或按英文描述让 ComfyUI 生成。')

$LblDesc = New-Object System.Windows.Forms.Label
$LblDesc.Text = '人物描述：'
$LblDesc.Location = New-Object System.Drawing.Point(15, 24)
$LblDesc.Size = New-Object System.Drawing.Size(130, 28)
$LblDesc.AutoEllipsis = $true
$G1.Controls.Add($LblDesc)
$Tip.SetToolTip($LblDesc, '角色参考图的英文画面描述（生成提示词）。')

$TxtDesc = New-Object System.Windows.Forms.TextBox
$TxtDesc.Location = New-Object System.Drawing.Point(150, 24)
$TxtDesc.Size = New-Object System.Drawing.Size(880, 28)
$TxtDesc.Text = 'character reference sheet, the same 22-year-old Chinese woman in every view, long black hair, pale blue silk hanfu with silver embroidery, front view, full body, neutral expression, plain light grey background, consistent face and outfit, soft studio lighting, photorealistic, sharp focus'
$G1.Controls.Add($TxtDesc)
$Tip.SetToolTip($TxtDesc, '角色参考图的英文画面描述（提示词），可用下方预设下拉一键套用。')

$Preset = New-Object System.Windows.Forms.ComboBox
$Preset.Location = New-Object System.Drawing.Point(150, 66)
$Preset.Size = New-Object System.Drawing.Size(300, 32)
$Preset.DropDownStyle = 'DropDownList'
[void]$Preset.Items.Add('古装女主（蓝衣）')
[void]$Preset.Items.Add('现代女主（白衬衫）')
[void]$Preset.Items.Add('古装男主（黑衣）')
[void]$Preset.Items.Add('自定义（使用上面文字）')
$Preset.SelectedIndex = 0
$G1.Controls.Add($Preset)
$Tip.SetToolTip($Preset, '快速套用预设人物描述（古装女主/现代女主/古装男主/自定义）。')

$BtnImport = New-Object System.Windows.Forms.Button
$BtnImport.Text = '导入已有照片…（可多选）'
$BtnImport.Location = New-Object System.Drawing.Point(470, 66)
$BtnImport.Size = New-Object System.Drawing.Size(215, 32)
Set-BtnStyle $BtnImport
$G1.Controls.Add($BtnImport)
$Tip.SetToolTip($BtnImport, '导入已有参考图（可多选）：第 1 张=女主 hero.png，第 2 张=男主 hero2.png。')

$BtnGenRef = New-Object System.Windows.Forms.Button
$BtnGenRef.Text = '按描述生成参考图'
$BtnGenRef.Location = New-Object System.Drawing.Point(690, 66)
$BtnGenRef.Size = New-Object System.Drawing.Size(190, 32)
Set-BtnStyle $BtnGenRef -Bg ([System.Drawing.Color]::FromArgb(219, 234, 254))
$G1.Controls.Add($BtnGenRef)
$Tip.SetToolTip($BtnGenRef, '按上面的英文描述，调用 ComfyUI 生成角色参考图（refs\hero.png）。')

$RefStatus = New-Object System.Windows.Forms.Label
$RefStatus.Location = New-Object System.Drawing.Point(150, 112)
$RefStatus.Size = New-Object System.Drawing.Size(880, 24)
$RefStatus.ForeColor = [System.Drawing.Color]::SeaGreen
$RefStatus.AutoEllipsis = $true
$RefStatus.Text = '当前参考图：refs\hero.png'
$G1.Controls.Add($RefStatus)
$Tip.SetToolTip($RefStatus, '显示当前参考图文件路径。')

# ---------------- novel -> json ----------------
$GN = New-Object System.Windows.Forms.GroupBox
$GN.Text = '② 导入小说转脚本（本地大模型自动拆分镜，生成 shots.json）'
$GN.Location = New-Object System.Drawing.Point(20, 240)
$GN.Size = New-Object System.Drawing.Size(1060, 170)
$GN.BackColor = [System.Drawing.Color]::White
$GN.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
$Form.Controls.Add($GN)

# 组标题旁的问号提示
$QN = New-Object System.Windows.Forms.Label
$QN.Text = '?'
$QN.Location = New-Object System.Drawing.Point(1035, 5)
$QN.Size = New-Object System.Drawing.Size(15, 15)
$QN.TextAlign = 'MiddleCenter'
$QN.BackColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$QN.ForeColor = [System.Drawing.Color]::FromArgb(75, 85, 99)
$QN.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9, [System.Drawing.FontStyle]::Bold)
$QN.BorderStyle = 'FixedSingle'
$GN.Controls.Add($QN)
$Tip.SetToolTip($QN, '② 小说转脚本：可先（可选）把长文切割成多份，再导入 txt，用本地大模型一键转成 shots.json。')

# y=26：切割文章按钮（先切长文） + 说明
$BtnSplitNovel = New-Object System.Windows.Forms.Button
$BtnSplitNovel.Text = '切割文章…（先切长文）'
$BtnSplitNovel.Location = New-Object System.Drawing.Point(15, 24)
$BtnSplitNovel.Size = New-Object System.Drawing.Size(200, 32)
Set-BtnStyle $BtnSplitNovel
$GN.Controls.Add($BtnSplitNovel)
$Tip.SetToolTip($BtnSplitNovel, '长文先切块：把 txt 按每份约 500 字切成多卷，再逐份转 JSON。')

$LblSplitHint = New-Object System.Windows.Forms.Label
$LblSplitHint.Text = '说明：长文先切块，再逐份转 JSON；份数自动按 500 字/份估算，可在切割对话框里手动调整。'
$LblSplitHint.Location = New-Object System.Drawing.Point(225, 24)
$LblSplitHint.Size = New-Object System.Drawing.Size(815, 24)
$LblSplitHint.ForeColor = [System.Drawing.Color]::DimGray
$LblSplitHint.AutoEllipsis = $true
$GN.Controls.Add($LblSplitHint)
$Tip.SetToolTip($LblSplitHint, '长文切割说明：份数按约 500 字/份自动估算，可在切割对话框中手动调整。')

# y=66：小说 txt 路径 + 导入
$TxtNovel = New-Object System.Windows.Forms.TextBox
$TxtNovel.Location = New-Object System.Drawing.Point(15, 62)
$TxtNovel.Size = New-Object System.Drawing.Size(830, 28)
$TxtNovel.Text = ''
$GN.Controls.Add($TxtNovel)
$Tip.SetToolTip($TxtNovel, '小说文本文件路径（点“导入小说文本…”后自动填充）。')

$BtnPickNovel = New-Object System.Windows.Forms.Button
$BtnPickNovel.Text = '导入小说文本…'
$BtnPickNovel.Location = New-Object System.Drawing.Point(860, 62)
$BtnPickNovel.Size = New-Object System.Drawing.Size(190, 32)
Set-BtnStyle $BtnPickNovel
$GN.Controls.Add($BtnPickNovel)
$Tip.SetToolTip($BtnPickNovel, '选择要转换的小说 txt/md 文件，转换结果保存到同目录 shots.json。')

# y=106：一键转JSON + 启动 LM/Ollama + 后端下拉
$BtnNovel2Json = New-Object System.Windows.Forms.Button
$BtnNovel2Json.Text = '一键转JSON'
$BtnNovel2Json.Location = New-Object System.Drawing.Point(15, 100)
$BtnNovel2Json.Size = New-Object System.Drawing.Size(180, 34)
Set-BtnStyle $BtnNovel2Json -Primary
$GN.Controls.Add($BtnNovel2Json)
$Tip.SetToolTip($BtnNovel2Json, '用本地大模型把小说拆成镜头，生成 shots.json；进度见下方进度条。')

$BtnLaunchLM = New-Object System.Windows.Forms.Button
$BtnLaunchLM.Text = '启动 LM/Ollama'
$BtnLaunchLM.Location = New-Object System.Drawing.Point(205, 100)
$BtnLaunchLM.Size = New-Object System.Drawing.Size(190, 34)
Set-BtnStyle $BtnLaunchLM
$GN.Controls.Add($BtnLaunchLM)
$Tip.SetToolTip($BtnLaunchLM, '按右侧下拉选择启动 LM Studio 或 Ollama；先启动服务，再点【一键转JSON】。')

$CmbBackend = New-Object System.Windows.Forms.ComboBox
$CmbBackend.Location = New-Object System.Drawing.Point(405, 100)
$CmbBackend.Size = New-Object System.Drawing.Size(170, 28)
$CmbBackend.DropDownStyle = 'DropDownList'
[void]$CmbBackend.Items.Add('LM Studio')
[void]$CmbBackend.Items.Add('Ollama')
$CmbBackend.SelectedIndex = 0
$GN.Controls.Add($CmbBackend)
$Tip.SetToolTip($CmbBackend, '选择本地大模型后端：LM Studio（默认，端口 1234）或 Ollama（端口 11434）。')

$LblLlm = New-Object System.Windows.Forms.Label
$LblLlm.Text = 'LM Studio (1234) / Ollama (11434) · 模型自动探测'
$LblLlm.Location = New-Object System.Drawing.Point(590, 100)
$LblLlm.Size = New-Object System.Drawing.Size(450, 24)
$LblLlm.ForeColor = [System.Drawing.Color]::DimGray
$LblLlm.AutoEllipsis = $true
$GN.Controls.Add($LblLlm)
$Tip.SetToolTip($LblLlm, '本地大模型后端默认端口：LM Studio 为 1234，Ollama 为 11434，模型自动探测。')

# y=140：JSON 进度条 + 状态
$JsonPrg = New-Object System.Windows.Forms.ProgressBar
$JsonPrg.Location = New-Object System.Drawing.Point(15, 140)
$JsonPrg.Size = New-Object System.Drawing.Size(500, 22)
$JsonPrg.Style = 'Continuous'
$GN.Controls.Add($JsonPrg)
$Tip.SetToolTip($JsonPrg, '小说转 JSON 的解析进度。')

$NovelStatus = New-Object System.Windows.Forms.Label
$NovelStatus.Location = New-Object System.Drawing.Point(530, 140)
$NovelStatus.Size = New-Object System.Drawing.Size(510, 24)
$NovelStatus.ForeColor = [System.Drawing.Color]::SeaGreen
$NovelStatus.AutoEllipsis = $true
$NovelStatus.Text = '未导入'
$GN.Controls.Add($NovelStatus)
$Tip.SetToolTip($NovelStatus, '小说转 JSON 的状态与结果路径。')

# ---------------- 中部控制条（温控状态；界面缩放已移至顶部 Header 中间） ----------------
$MidBar = New-Object System.Windows.Forms.Panel
$MidBar.Location = New-Object System.Drawing.Point(20, 420)
$MidBar.Size = New-Object System.Drawing.Size(1060, 46)
$MidBar.BackColor = [System.Drawing.Color]::White
$MidBar.BorderStyle = 'FixedSingle'
$Form.Controls.Add($MidBar)

$LblTemps = New-Object System.Windows.Forms.Label
$LblTemps.Text = '温控：读取中…'
$LblTemps.Location = New-Object System.Drawing.Point(15, 10)
$LblTemps.Size = New-Object System.Drawing.Size(775, 26)
$LblTemps.TextAlign = 'MiddleLeft'
$LblTemps.ForeColor = [System.Drawing.Color]::DimGray
$LblTemps.AutoEllipsis = $true
$MidBar.Controls.Add($LblTemps)
$Tip.SetToolTip($LblTemps, '温控状态：CPU/GPU 温度、是否暂停降温（数据来自 TempGuard\temps.json）。')

# ---------------- batch ----------------
$G2 = New-Object System.Windows.Forms.GroupBox
$G2.Text = '③ 批量生成视频（读取 shots.json，一个镜头一个镜头排队）'
$G2.Location = New-Object System.Drawing.Point(20, 476)
$G2.Size = New-Object System.Drawing.Size(1060, 230)
$G2.BackColor = [System.Drawing.Color]::White
$G2.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
$Form.Controls.Add($G2)

$Q2 = New-Object System.Windows.Forms.Label
$Q2.Text = '?'
$Q2.Location = New-Object System.Drawing.Point(1035, 5)
$Q2.Size = New-Object System.Drawing.Size(15, 15)
$Q2.TextAlign = 'MiddleCenter'
$Q2.BackColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$Q2.ForeColor = [System.Drawing.Color]::FromArgb(75, 85, 99)
$Q2.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9, [System.Drawing.FontStyle]::Bold)
$Q2.BorderStyle = 'FixedSingle'
$G2.Controls.Add($Q2)
$Tip.SetToolTip($Q2, '③ 批量生成：读取 shots.json，一个镜头一个镜头排队，进度显示在下方进度条。')

$TxtShots = New-Object System.Windows.Forms.TextBox
$TxtShots.Location = New-Object System.Drawing.Point(15, 26)
$TxtShots.Size = New-Object System.Drawing.Size(840, 28)
$TxtShots.Text = $ShotsDefault
$G2.Controls.Add($TxtShots)
$Tip.SetToolTip($TxtShots, 'shots.json 路径：分镜脚本，批量生成按它逐镜排队。')

$BtnPickShots = New-Object System.Windows.Forms.Button
$BtnPickShots.Text = '选择 shots.json…'
$BtnPickShots.Location = New-Object System.Drawing.Point(865, 26)
$BtnPickShots.Size = New-Object System.Drawing.Size(165, 32)
Set-BtnStyle $BtnPickShots
$G2.Controls.Add($BtnPickShots)
$Tip.SetToolTip($BtnPickShots, '选择已有的 shots.json 分镜文件作为批量输入。')

$BtnBatch = New-Object System.Windows.Forms.Button
$BtnBatch.Text = '开始批量生成'
$BtnBatch.Location = New-Object System.Drawing.Point(15, 70)
$BtnBatch.Size = New-Object System.Drawing.Size(180, 32)
Set-BtnStyle $BtnBatch -Primary
$G2.Controls.Add($BtnBatch)
$Tip.SetToolTip($BtnBatch, '按上面 shots.json 逐镜排队生成，进度见下方进度条；开始前会做显存/批次预检。')

$BtnComfy = New-Object System.Windows.Forms.Button
$BtnComfy.Text = '启动 ComfyUI'
$BtnComfy.Location = New-Object System.Drawing.Point(205, 70)
$BtnComfy.Size = New-Object System.Drawing.Size(160, 32)
Set-BtnStyle $BtnComfy
$G2.Controls.Add($BtnComfy)
$Tip.SetToolTip($BtnComfy, '启动 ComfyUI 服务（8188 端口）并等待就绪，就绪后自动打开界面。')

$ChkOverwrite = New-Object System.Windows.Forms.CheckBox
$ChkOverwrite.Text = '覆盖已存在的镜头'
$ChkOverwrite.Location = New-Object System.Drawing.Point(380, 70)
$ChkOverwrite.Size = New-Object System.Drawing.Size(180, 24)
$G2.Controls.Add($ChkOverwrite)
$Tip.SetToolTip($ChkOverwrite, '勾选后重新生成已存在的镜头；不勾则跳过已生成的镜头，节省时间。')

$LblQual = New-Object System.Windows.Forms.Label
$LblQual.Text = '画幅/清晰度'
$LblQual.Location = New-Object System.Drawing.Point(575, 70)
$LblQual.Size = New-Object System.Drawing.Size(90, 24)
$LblQual.AutoEllipsis = $true
$G2.Controls.Add($LblQual)
$Tip.SetToolTip($LblQual, '输出画幅与分辨率，横屏快、竖屏适合手机播放。')

$CmbQual = New-Object System.Windows.Forms.ComboBox
$CmbQual.Location = New-Object System.Drawing.Point(675, 70)
$CmbQual.Size = New-Object System.Drawing.Size(370, 28)
$CmbQual.DropDownStyle = 'DropDownList'
[void]$CmbQual.Items.Add('横屏 768×512（最快）')
[void]$CmbQual.Items.Add('横屏 896×512')
[void]$CmbQual.Items.Add('横屏 1024×576（最清晰）')
[void]$CmbQual.Items.Add('竖屏 512×768（2:3，同像素）')
[void]$CmbQual.Items.Add('竖屏 576×1024（9:16 原生，+50%）')
$CmbQual.SelectedIndex = 0
$G2.Controls.Add($CmbQual)
$Tip.SetToolTip($CmbQual, '竖屏 576×1024 后期 2x → 1080×1920；改分辨率约重编译 1 分钟')


$BtnPause = New-Object System.Windows.Forms.Button
$BtnPause.Text = '暂停'
$BtnPause.Location = New-Object System.Drawing.Point(15, 114)
$BtnPause.Size = New-Object System.Drawing.Size(120, 32)
$BtnPause.Enabled = $false
Set-BtnStyle $BtnPause
$G2.Controls.Add($BtnPause)
$Tip.SetToolTip($BtnPause, '挂起当前任务（当前镜头会自己跑完），点【继续】恢复；不中断已完成的镜头。')

$BtnAbort = New-Object System.Windows.Forms.Button
$BtnAbort.Text = '放弃任务'
$BtnAbort.Location = New-Object System.Drawing.Point(145, 114)
$BtnAbort.Size = New-Object System.Drawing.Size(130, 32)
$BtnAbort.Enabled = $false
Set-BtnStyle $BtnAbort -Bg ([System.Drawing.Color]::FromArgb(255, 225, 225))
$G2.Controls.Add($BtnAbort)
$Tip.SetToolTip($BtnAbort, '彻底放弃当前任务：终止进程、中断 ComfyUI 当前镜头；已完成镜头保留。')

$PrgBar = New-Object System.Windows.Forms.ProgressBar
$PrgBar.Location = New-Object System.Drawing.Point(475, 114)
$PrgBar.Size = New-Object System.Drawing.Size(570, 22)
$PrgBar.Style = 'Continuous'
$G2.Controls.Add($PrgBar)
$Tip.SetToolTip($PrgBar, '批量生成进度：统计输出目录里已生成的 shot_XXX.mp4 数量。')

$LblProg = New-Object System.Windows.Forms.Label
$LblProg.Text = '进度：—'
$LblProg.Location = New-Object System.Drawing.Point(285, 114)
$LblProg.Size = New-Object System.Drawing.Size(180, 22)
$LblProg.ForeColor = [System.Drawing.Color]::DimGray
$LblProg.AutoEllipsis = $true
$G2.Controls.Add($LblProg)
$Tip.SetToolTip($LblProg, '批量生成进度：已生成镜头数 / 分镜总数，与右侧进度条同步。')

$ChkChain = New-Object System.Windows.Forms.CheckBox
$ChkChain.Text = '跨镜接力（Motion）'
$ChkChain.Location = New-Object System.Drawing.Point(475, 158)
$ChkChain.Size = New-Object System.Drawing.Size(205, 24)
$G2.Controls.Add($ChkChain)
$ChkChain.Checked = $true
$Tip.SetToolTip($ChkChain, '跨镜接力：把上一镜的运动上下文传给下一镜，保持动作连贯（默认勾选）。')

$ChkSla = New-Object System.Windows.Forms.CheckBox
$ChkSla.Text = 'SLA 稀疏加速（0.85）'
$ChkSla.Location = New-Object System.Drawing.Point(15, 158)
$ChkSla.Size = New-Object System.Drawing.Size(210, 24)
$G2.Controls.Add($ChkSla)
$ChkSla.Checked = $false
$Tip.SetToolTip($ChkSla, 'SLA 稀疏注意力加速（0.85）：可提速但可能略降稳定性，默认不勾。')

$ChkFa = New-Object System.Windows.Forms.CheckBox
$ChkFa.Text = 'RDNA3 Flash Attention'
$ChkFa.Location = New-Object System.Drawing.Point(240, 158)
$ChkFa.Size = New-Object System.Drawing.Size(220, 24)
$ChkFa.Checked = $true
$G2.Controls.Add($ChkFa)
$Tip.SetToolTip($ChkFa, 'RDNA3 Flash Attention：AMD RDNA3 显卡的加速选项，默认勾选。')

$LblProfile = New-Object System.Windows.Forms.Label
$LblProfile.Text = '硬件档位'
$LblProfile.Location = New-Object System.Drawing.Point(690, 160)
$LblProfile.Size = New-Object System.Drawing.Size(76, 20)
$LblProfile.AutoSize = $false
$G2.Controls.Add($LblProfile)
$Tip.SetToolTip($LblProfile, '硬件分档：rdna3_high/mid/low 为 A 卡档位，nvidia_infra 为 N 卡基础设施。切换会同步 FA/SLA 勾选。')

$CmbProfile = New-Object System.Windows.Forms.ComboBox
$CmbProfile.Location = New-Object System.Drawing.Point(766, 157)
$CmbProfile.Size = New-Object System.Drawing.Size(170, 26)
$CmbProfile.DropDownStyle = 'DropDownList'
$G2.Controls.Add($CmbProfile)
$Tip.SetToolTip($CmbProfile, '硬件档位：默认读 config.json 的 hardware.profile；这里只影响本次运行，命令行 > 档位 > config。')

$script:MaxBatch5s = 2
$script:MaxBatchShort = 5
$profDir = Join-Path $Root 'profiles'
$profNames = @()
if (Test-Path $profDir) { $profNames = @(Get-ChildItem -Path $profDir -Filter '*.json' | Sort-Object Name | ForEach-Object { $_.BaseName }) }
foreach ($pn in $profNames) { [void]$CmbProfile.Items.Add($pn) }
$profDefault = ''
try {
    $cfgProf = Get-Content (Join-Path $Root 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($cfgProf.hardware -and $cfgProf.hardware.profile) { $profDefault = [string]$cfgProf.hardware.profile }
} catch { }
if ($CmbProfile.Items.Count -gt 0) {
    if ($profDefault -and ($profNames -contains $profDefault)) { $CmbProfile.SelectedItem = $profDefault } else { $CmbProfile.SelectedIndex = 0 }
}
function Update-ProfileChecks {
    try {
        $name = [string]$CmbProfile.SelectedItem
        if (-not $name) { return }
        $pf = Join-Path $Root ('profiles\' + $name + '.json')
        if (-not (Test-Path $pf)) { return }
        $pj = Get-Content $pf -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($null -ne $pj.generation.rdna3fa) { $ChkFa.Checked = [bool]$pj.generation.rdna3fa }
        if ($pj.generation.sla -and $null -ne $pj.generation.sla.enabled) { $ChkSla.Checked = [bool]$pj.generation.sla.enabled }
        if ($pj.batch -and $null -ne $pj.batch.max_batch_5s) { $script:MaxBatch5s = [int]$pj.batch.max_batch_5s }
        if ($pj.batch -and $null -ne $pj.batch.max_batch_short) { $script:MaxBatchShort = [int]$pj.batch.max_batch_short }
    } catch { }
}
$CmbProfile.add_SelectedIndexChanged({ Update-ProfileChecks })
Update-ProfileChecks

$ChkKeepLoaded = New-Object System.Windows.Forms.CheckBox
$ChkKeepLoaded.Text = '保留模型'
$ChkKeepLoaded.Location = New-Object System.Drawing.Point(15, 188)
$ChkKeepLoaded.Size = New-Object System.Drawing.Size(150, 24)
$G2.Controls.Add($ChkKeepLoaded)
$Tip.SetToolTip($ChkKeepLoaded, '保留模型：勾选后传 --keep-loaded，批次间不释放已加载的模型，省去重复加载。')

$ChkNoFaceGuard = New-Object System.Windows.Forms.CheckBox
$ChkNoFaceGuard.Text = '关人脸保护'
$ChkNoFaceGuard.Location = New-Object System.Drawing.Point(170, 188)
$ChkNoFaceGuard.Size = New-Object System.Drawing.Size(170, 24)
$G2.Controls.Add($ChkNoFaceGuard)
$Tip.SetToolTip($ChkNoFaceGuard, '关人脸保护：勾选后传 --no-face-guard，关闭自动把宽景别改写为中近景的兜底保护。')

$ChkAllowBig = New-Object System.Windows.Forms.CheckBox
$ChkAllowBig.Text = '允许大批次'
$ChkAllowBig.Location = New-Object System.Drawing.Point(345, 188)
$ChkAllowBig.Size = New-Object System.Drawing.Size(150, 24)
$G2.Controls.Add($ChkAllowBig)
$Tip.SetToolTip($ChkAllowBig, '允许大批次：勾选后传 --allow-big-batch，跳过批次保护，可整片一次排队（低显存慎用）。')

$LblChainCtx = New-Object System.Windows.Forms.Label
$LblChainCtx.Text = '接力帧'
$LblChainCtx.Location = New-Object System.Drawing.Point(505, 190)
$LblChainCtx.Size = New-Object System.Drawing.Size(60, 22)
$G2.Controls.Add($LblChainCtx)
$Tip.SetToolTip($LblChainCtx, '接力帧数：跨镜接力传给下一镜的上下文帧数，对应 --chain-context。')

$NudChainCtx = New-Object System.Windows.Forms.NumericUpDown
$NudChainCtx.Location = New-Object System.Drawing.Point(570, 187)
$NudChainCtx.Size = New-Object System.Drawing.Size(60, 25)
$NudChainCtx.Minimum = 5
$NudChainCtx.Maximum = 56
$NudChainCtx.Value = 22
$G2.Controls.Add($NudChainCtx)
$Tip.SetToolTip($NudChainCtx, '接力帧数（默认 22）：空或非法时回退 22；对应 run_batch.py --chain-context。')

$LblSla = New-Object System.Windows.Forms.Label
$LblSla.Text = 'SLA'
$LblSla.Location = New-Object System.Drawing.Point(640, 190)
$LblSla.Size = New-Object System.Drawing.Size(40, 22)
$G2.Controls.Add($LblSla)
$Tip.SetToolTip($LblSla, 'SLA 系数：可留空，留空或非法时用默认 0.85；对应 run_batch.py --sla。')

$TxtSla = New-Object System.Windows.Forms.TextBox
$TxtSla.Location = New-Object System.Drawing.Point(685, 187)
$TxtSla.Size = New-Object System.Drawing.Size(55, 25)
$TxtSla.Text = '0.85'
$G2.Controls.Add($TxtSla)
$Tip.SetToolTip($TxtSla, 'SLA 系数（默认 0.85）：勾选 SLA 时生效，留空或非法时回退 0.85。')


# ---------------- assemble ----------------
$G3 = New-Object System.Windows.Forms.GroupBox
$G3.Text = '④ 拼接 + 字幕 + 自动配音'
$G3.Location = New-Object System.Drawing.Point(20, 716)
$G3.Size = New-Object System.Drawing.Size(1060, 170)
$G3.BackColor = [System.Drawing.Color]::White
$G3.ForeColor = [System.Drawing.Color]::FromArgb(31, 41, 55)
$Form.Controls.Add($G3)

$Q3 = New-Object System.Windows.Forms.Label
$Q3.Text = '?'
$Q3.Location = New-Object System.Drawing.Point(1035, 5)
$Q3.Size = New-Object System.Drawing.Size(15, 15)
$Q3.TextAlign = 'MiddleCenter'
$Q3.BackColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$Q3.ForeColor = [System.Drawing.Color]::FromArgb(75, 85, 99)
$Q3.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9, [System.Drawing.FontStyle]::Bold)
$Q3.BorderStyle = 'FixedSingle'
$G3.Controls.Add($Q3)
$Tip.SetToolTip($Q3, '④ 拼接 + 字幕 + 自动配音：把生成的镜头拼成成片，生成字幕并做 TTS 配音。')

$BtnAssemble = New-Object System.Windows.Forms.Button
$BtnAssemble.Text = '拼接成片并生成字幕'
$BtnAssemble.Location = New-Object System.Drawing.Point(15, 24)
$BtnAssemble.Size = New-Object System.Drawing.Size(215, 36)
Set-BtnStyle $BtnAssemble
$G3.Controls.Add($BtnAssemble)
$Tip.SetToolTip($BtnAssemble, '调用 assemble.py 把镜头拼成成片，生成字幕并按需配音。')

$ChkBurn = New-Object System.Windows.Forms.CheckBox
$ChkBurn.Text = '把字幕烧进画面'
$ChkBurn.Location = New-Object System.Drawing.Point(245, 24)
$ChkBurn.Size = New-Object System.Drawing.Size(165, 24)
$G3.Controls.Add($ChkBurn)
$Tip.SetToolTip($ChkBurn, '把字幕直接烧进视频画面（硬字幕）；不勾则输出外挂字幕。')

$ChkTTS = New-Object System.Windows.Forms.CheckBox
$ChkTTS.Text = '自动TTS配音（含旁白）'
$ChkTTS.Location = New-Object System.Drawing.Point(425, 24)
$ChkTTS.Size = New-Object System.Drawing.Size(190, 24)
$ChkTTS.Checked = $true
$G3.Controls.Add($ChkTTS)
$Tip.SetToolTip($ChkTTS, '自动 TTS 配音（含旁白）；任务运行中会被临时禁用。')

$BtnGuardLog = New-Object System.Windows.Forms.Button
$BtnGuardLog.Text = '温控日志'
$BtnGuardLog.Location = New-Object System.Drawing.Point(630, 24)
$BtnGuardLog.Size = New-Object System.Drawing.Size(150, 36)
Set-BtnStyle $BtnGuardLog
$G3.Controls.Add($BtnGuardLog)
$Tip.SetToolTip($BtnGuardLog, '打开温控守护 TempGuard 的 guard.log 日志，排查 GPU 过热暂停。')

$BtnOpenOut = New-Object System.Windows.Forms.Button
$BtnOpenOut.Text = '打开输出目录'
$BtnOpenOut.Location = New-Object System.Drawing.Point(795, 24)
$BtnOpenOut.Size = New-Object System.Drawing.Size(250, 36)
Set-BtnStyle $BtnOpenOut
$G3.Controls.Add($BtnOpenOut)
$Tip.SetToolTip($BtnOpenOut, '用资源管理器打开输出根目录（默认 ..\ComfyUI\output\novel）。')

$LblVoice = New-Object System.Windows.Forms.Label
$LblVoice.Text = '台词音色'
$LblVoice.Location = New-Object System.Drawing.Point(15, 70)
$LblVoice.Size = New-Object System.Drawing.Size(75, 24)
$LblVoice.AutoEllipsis = $true
$G3.Controls.Add($LblVoice)
$Tip.SetToolTip($LblVoice, '台词（对白）音色标签：对应右侧下拉，为角色对白选择配音音色。')

$CmbVoice = New-Object System.Windows.Forms.ComboBox
$CmbVoice.Location = New-Object System.Drawing.Point(95, 70)
$CmbVoice.Size = New-Object System.Drawing.Size(200, 28)
$CmbVoice.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbVoice)
$Tip.SetToolTip($CmbVoice, '台词（对白）所用音色，按配音引擎列出可选音色。')

$LblNarr = New-Object System.Windows.Forms.Label
$LblNarr.Text = '旁白音色'
$LblNarr.Location = New-Object System.Drawing.Point(307, 70)
$LblNarr.Size = New-Object System.Drawing.Size(75, 24)
$LblNarr.AutoEllipsis = $true
$G3.Controls.Add($LblNarr)
$Tip.SetToolTip($LblNarr, '旁白音色标签：对应右侧下拉，为旁白选择配音音色。')

$CmbNarr = New-Object System.Windows.Forms.ComboBox
$CmbNarr.Location = New-Object System.Drawing.Point(387, 70)
$CmbNarr.Size = New-Object System.Drawing.Size(200, 28)
$CmbNarr.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbNarr)
$Tip.SetToolTip($CmbNarr, '旁白所用音色，通常选沉稳男声。')

$LblFemale = New-Object System.Windows.Forms.Label
$LblFemale.Text = '女主音色'
$LblFemale.Location = New-Object System.Drawing.Point(599, 70)
$LblFemale.Size = New-Object System.Drawing.Size(75, 24)
$LblFemale.AutoEllipsis = $true
$G3.Controls.Add($LblFemale)
$Tip.SetToolTip($LblFemale, '女主音色标签：对应右侧下拉，为女主台词选择配音音色。')

$CmbFemale = New-Object System.Windows.Forms.ComboBox
$CmbFemale.Location = New-Object System.Drawing.Point(679, 70)
$CmbFemale.Size = New-Object System.Drawing.Size(200, 28)
$CmbFemale.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbFemale)
$Tip.SetToolTip($CmbFemale, '女主台词所用音色，默认选温柔女声。')

$LblTtsHint = New-Object System.Windows.Forms.Label
$LblTtsHint.Text = '背景30% · 自动闪避'
$LblTtsHint.Location = New-Object System.Drawing.Point(891, 70)
$LblTtsHint.Size = New-Object System.Drawing.Size(154, 24)
$LblTtsHint.ForeColor = [System.Drawing.Color]::DimGray
$LblTtsHint.AutoEllipsis = $true
$G3.Controls.Add($LblTtsHint)
$Tip.SetToolTip($LblTtsHint, '配音混音规则：背景音乐压到 30%，人声出现处自动闪避。')

$LblEngine = New-Object System.Windows.Forms.Label
$LblEngine.Text = '配音引擎'
$LblEngine.Location = New-Object System.Drawing.Point(15, 104)
$LblEngine.Size = New-Object System.Drawing.Size(75, 24)
$LblEngine.AutoEllipsis = $true
$G3.Controls.Add($LblEngine)
$Tip.SetToolTip($LblEngine, '配音引擎标签：对应右侧下拉，选择讯飞或 Edge-TTS 配音引擎。')

$CmbEngine = New-Object System.Windows.Forms.ComboBox
$CmbEngine.Location = New-Object System.Drawing.Point(95, 104)
$CmbEngine.Size = New-Object System.Drawing.Size(200, 28)
$CmbEngine.DropDownStyle = 'DropDownList'
[void]$CmbEngine.Items.Add('讯飞语音合成（推荐）')
[void]$CmbEngine.Items.Add('Edge-TTS（微软·免费）')
$G3.Controls.Add($CmbEngine)
$Tip.SetToolTip($CmbEngine, '配音引擎：讯飞语音合成（需配置）或 Edge-TTS（微软免费）。')

$BtnPreview = New-Object System.Windows.Forms.Button
$BtnPreview.Text = '试听'
$BtnPreview.Location = New-Object System.Drawing.Point(310, 104)
$BtnPreview.Size = New-Object System.Drawing.Size(90, 30)
Set-BtnStyle $BtnPreview
$G3.Controls.Add($BtnPreview)
$Tip.SetToolTip($BtnPreview, '用当前台词音色合成一段试听 mp3 并播放。')

$BtnFaceCheck = New-Object System.Windows.Forms.Button
$BtnFaceCheck.Text = '人脸体检'
$BtnFaceCheck.Location = New-Object System.Drawing.Point(405, 104)
$BtnFaceCheck.Size = New-Object System.Drawing.Size(160, 30)
Set-BtnStyle $BtnFaceCheck
$G3.Controls.Add($BtnFaceCheck)
$Tip.SetToolTip($BtnFaceCheck, '用 check_faces.py 检查已生成镜头的人脸稳定性，低于 65 分建议换 seed 重跑。')

# ---------------- 运行日志（只读多行，长行不换行） ----------------
$LogBox = New-Object System.Windows.Forms.TextBox
$LogBox.Location = New-Object System.Drawing.Point(20, 898)
$LogBox.Size = New-Object System.Drawing.Size(1060, 150)
$LogBox.Multiline = $true
$LogBox.ScrollBars = 'Vertical'
$LogBox.ReadOnly = $true
$LogBox.WordWrap = $false
$LogBox.BackColor = [System.Drawing.Color]::White
$LogBox.ForeColor = [System.Drawing.Color]::FromArgb(30, 41, 55)
$LogBox.Font = New-Object System.Drawing.Font('Consolas', 10.5)
$LogBox.Anchor = 'Top, Left, Right, Bottom'
$Form.Controls.Add($LogBox)
$Tip.SetToolTip($LogBox, '运行日志（只读）。双击本框可把全部日志复制到剪贴板；滚动条可上下翻看历史日志。')
$LogBox.Add_MouseDoubleClick({ if ($LogBox.Text) { Set-Clipboard $LogBox.Text; Add-Log '日志已复制到剪贴板' } })

# 底部独立状态行：与上方日志区同宽，文字垂直居中，左右留白与整体一致
$Status = New-Object System.Windows.Forms.Label
$Status.Text = '就绪'
$Status.Location = New-Object System.Drawing.Point(20, 1060)
$Status.Size = New-Object System.Drawing.Size(1060, 24)
$Status.TextAlign = 'MiddleLeft'
$Status.ForeColor = [System.Drawing.Color]::DimGray
$Status.AutoEllipsis = $true
$Form.Controls.Add($Status)
$Tip.SetToolTip($Status, '当前任务状态提示：就绪、运行中、暂停、温度告警等，文字颜色随状态变化。')


function Add-Log([string]$s) {
    $LogBox.AppendText($s + "`r`n")
    $LogBox.SelectionStart = $LogBox.TextLength
    $LogBox.ScrollToCaret()
    [System.Windows.Forms.Application]::DoEvents()
}

function Set-Busy([bool]$busy) {
    foreach ($b in @($BtnImport, $BtnGenRef, $BtnPickNovel, $BtnNovel2Json, $BtnSplitNovel, $BtnLaunchLM, $BtnPickShots, $BtnBatch, $BtnComfy, $BtnAssemble, $BtnOpenOut)) {
        $b.Enabled = -not $busy
    }
    $BtnPause.Enabled = $busy
    $BtnAbort.Enabled = $busy
    if (-not $busy) {
        $BtnPause.Text = '暂停'
        $script:Paused = $false
        $ChkTTS.Enabled = $true
    } else {
        $ChkTTS.Enabled = $false
    }
    if ($busy) { if (-not $script:Paused) { $Status.Text = '任务运行中，请等待…'; $Status.ForeColor = [System.Drawing.Color]::DarkOrange } }
    elseif ($script:Proc -eq $null) { $Status.Text = '就绪'; $Status.ForeColor = [System.Drawing.Color]::DimGray }
}

function Suspend-Proc([int]$procId) {
    $h = [NativeProc]::OpenProcess(0x0800, $false, $procId)
    if ($h -eq [IntPtr]::Zero) { return $false }
    $rc = [NativeProc]::NtSuspendProcess($h)
    [NativeProc]::CloseHandle($h) | Out-Null
    return ($rc -eq 0)
}

function Resume-Proc([int]$procId) {
    $h = [NativeProc]::OpenProcess(0x0800, $false, $procId)
    if ($h -eq [IntPtr]::Zero) { return $false }
    $rc = [NativeProc]::NtResumeProcess($h)
    [NativeProc]::CloseHandle($h) | Out-Null
    return ($rc -eq 0)
}

function Start-Py([string[]]$pyArgs, [string]$label) {
    if ($script:Proc -and -not $script:Proc.HasExited) {
        [System.Windows.Forms.MessageBox]::Show('已有任务在运行，请等待结束。')
        return
    }
    Set-Busy $true
    Add-Log "==== $label ===="
    $script:OutFile = Join-Path $env:TEMP ("pipe_out_" + [guid]::NewGuid().ToString('N') + ".txt")
    $script:ErrFile = Join-Path $env:TEMP ("pipe_err_" + [guid]::NewGuid().ToString('N') + ".txt")
    $script:ReadOut = 0; $script:ReadErr = 0
    $script:CodeFile = Join-Path $env:TEMP ("pipe_code_" + [guid]::NewGuid().ToString('N') + ".txt")
    $argLine = (@('runner.py') + $pyArgs | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' }) -join ' '
    # 输出直接落盘：日志能实时滚出来，也不会因为管道没人读而把 python 卡死
    # 退出码由 runner.py 写进 $script:CodeFile（Start-Process 拿不到子进程退出码）
    $env:PYTHONIOENCODING = 'utf-8'
    $env:DSH_EXIT_FILE = $script:CodeFile
    try {
        $script:Proc = Start-Process -FilePath $Py -ArgumentList $argLine `
            -WorkingDirectory $Root -PassThru -NoNewWindow `
            -RedirectStandardOutput $script:OutFile -RedirectStandardError $script:ErrFile
    } catch {
        Add-Log ('启动失败：' + $_.Exception.Message)
        Set-Busy $false
        return
    }
    $script:Timer.Start()
}

function Read-New([string]$file, [ref]$pos, [System.Windows.Forms.TextBox]$box) {
    if (-not (Test-Path $file)) { return }
    try {
        $all = [System.IO.File]::ReadAllText($file, [System.Text.Encoding]::UTF8)
    } catch { return }
    if ($all.Length -gt $pos.Value) {
        $chunk = $all.Substring($pos.Value)
        $pos.Value = $all.Length
        $box.AppendText($chunk)
        $box.SelectionStart = $box.TextLength
        $box.ScrollToCaret()
        if ($chunk -match 'PROGRESS (\d+) (\d+)') {
            $i=[int]$Matches[1]; $n=[int]$Matches[2]
            if ($n -gt 0) {
                $JsonPrg.Value = [Math]::Min(100, [int](100 * $i / $n))
                $LblProg.Text = "JSON 第 $i/$n 块"
                $Status.Text = "小说转JSON：第 $i/$n 块"
                $Status.ForeColor = [System.Drawing.Color]::DarkOrange
                if ($i -ge $n) { $Status.Text = '小说转JSON：最后一块解析中…' }
            }
        } elseif ($chunk -match 'GPU过热暂停解除') {
            $Status.Text = 'GPU 已降温，继续生成'
            $Status.ForeColor = [System.Drawing.Color]::SeaGreen
        } elseif ($chunk -match 'GPU过热暂停') {
            $Status.Text = '⚠⚠ GPU 过热，已自动暂停降温！挂机时请留意 ⚠⚠'
            $Status.ForeColor = [System.Drawing.Color]::Red
            $LogBox.BackColor = [System.Drawing.Color]::FromArgb(255, 235, 235)
        } elseif ($chunk -match '批处理结束') {
            $LogBox.BackColor = [System.Drawing.Color]::White
        }
    }
}

function Update-Temps {
    if (((Get-Date) - $script:LastTempRead).TotalSeconds -lt 2) { return }
    $script:LastTempRead = Get-Date
    if (-not (Test-Path $GuardState)) {
        $LblTemps.Text = '温控：未启动（找不到 temps.json）'
        $LblTemps.ForeColor = [System.Drawing.Color]::DimGray
        return
    }
    try {
        $j = Get-Content $GuardState -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch { return }
    $age = 999
    try { $age = ((Get-Date) - [datetime]::Parse($j.ts)).TotalSeconds } catch {}
    if ($age -gt 30) {
        $LblTemps.Text = '温控：已停止（数据 ' + [int]$age + ' 秒未更新）'
        $LblTemps.ForeColor = [System.Drawing.Color]::DimGray
        if (((Get-Date) - $script:LastGuardTry).TotalSeconds -gt 60) {
            $script:LastGuardTry = Get-Date
            [void](Start-GuardTask)
        }
        return
    }
    $cp = if ($null -eq $j.cpu) { '--' } else { '{0:N0}' -f $j.cpu }
    $gp = if ($null -eq $j.gpu) { '--' } else { '{0:N0}' -f $j.gpu }
    if ($null -ne $j.hot) { $gp = $gp + '(热点' + ('{0:N0}' -f $j.hot) + ')' }
    $src = if ($j.source) { $j.source } else { '?' }
    $base = "CPU $cp℃ │ GPU $gp℃ │ 墙 $($j.cpu_wall)/$($j.gpu_wall)℃ │ $src"
    $overCpu = ($null -ne $j.cpu) -and ($j.cpu -ge $j.cpu_wall)
    $overGpu = ($null -ne $j.gpu) -and ($j.gpu -ge $j.gpu_wall)
    if ($j.state -eq 'paused') {
        $LblTemps.Text = '⏸ 温控暂停中 │ ' + $base
        $LblTemps.ForeColor = [System.Drawing.Color]::Red
        $LblTemps.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10, [System.Drawing.FontStyle]::Bold)
    } elseif ($null -eq $j.cpu -and $null -eq $j.gpu) {
        $LblTemps.Text = '温度不可读：请在 HWiNFO 里开 CSV 日志'
        $LblTemps.ForeColor = [System.Drawing.Color]::DarkOrange
        $LblTemps.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    } elseif ($overCpu -or $overGpu) {
        $LblTemps.Text = '⚠ 接近/超过温度墙 │ ' + $base
        $LblTemps.ForeColor = [System.Drawing.Color]::DarkOrange
        $LblTemps.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10, [System.Drawing.FontStyle]::Bold)
    } elseif ($j.state -eq 'idle') {
        $LblTemps.Text = '温度监护中（ComfyUI 空闲）│ ' + $base
        $LblTemps.ForeColor = [System.Drawing.Color]::SeaGreen
        $LblTemps.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    } else {
        $LblTemps.Text = '✔ 温控正常 │ ' + $base
        $LblTemps.ForeColor = [System.Drawing.Color]::SeaGreen
        $LblTemps.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    }
}

# 纯函数：解析日志中的“完成 <id>（<N>s）”行，统计平均单镜耗时与预计剩余（不统计失败行）
function Get-ProgressEta([string[]]$lines, [int]$total) {
    $done = 0
    $sumSec = 0.0
    foreach ($ln in $lines) {
        if ($ln -match '完成\s+[0-9]+.*?（\s*([0-9]+(?:\.[0-9]+)?)\s*s）') {
            $done++
            try { $sumSec += [double]$Matches[1] } catch { }
        }
    }
    if ($done -le 0) { return @{ Done = 0; AvgSec = 0; EtaSec = 0 } }
    $avg = $sumSec / $done
    $eta = 0
    if ($total -gt $done) { $eta = [int][Math]::Round(($total - $done) * $avg) }
    return @{ Done = $done; AvgSec = $avg; EtaSec = $eta }
}

$script:Timer.Add_Tick({
    Update-Temps
    if ($script:Proc) {
        Read-New $script:OutFile ([ref]$script:ReadOut) $LogBox
        Read-New $script:ErrFile ([ref]$script:ReadErr) $LogBox
        # 进度条：统计输出目录里的 shot_XXX.mp4 数量
        if ($script:BatchTotal -gt 0 -and $script:BatchOutDir) {
            $n = @(Get-ChildItem -Path $script:BatchOutDir -Filter 'shot_*.mp4' -ErrorAction SilentlyContinue).Count
            if ($n -gt $script:BatchTotal) { $n = $script:BatchTotal }
            $PrgBar.Maximum = $script:BatchTotal
            $PrgBar.Value = $n
            # ETA：读本次运行日志，统计“完成 <id>（<N>s）”的平均单镜与预计剩余（失败行不计）
            $etaLines = @()
            if ($script:OutFile -and (Test-Path $script:OutFile)) {
                try { $etaLines = @(Get-Content $script:OutFile -Encoding UTF8 -ErrorAction SilentlyContinue) } catch { $etaLines = @() }
            }
            $eta = Get-ProgressEta $etaLines $script:BatchTotal
            if ($eta.Done -gt 0) {
                $avgTxt = '{0:0.#}' -f $eta.AvgSec
                $etaTxt = '{0:0}' -f $eta.EtaSec
                $LblProg.Text = "进度：$($eta.Done)/$($script:BatchTotal) · 平均 $($avgTxt)s · 预计剩余 $($etaTxt)s"
            } else {
                $LblProg.Text = "已生成 $n / $($script:BatchTotal)"
            }
        }
        if ($script:Proc.HasExited) {
            Start-Sleep -Milliseconds 250
            Read-New $script:OutFile ([ref]$script:ReadOut) $LogBox
            Read-New $script:ErrFile ([ref]$script:ReadErr) $LogBox
            $code = ''
            for ($i = 0; $i -lt 6 -and -not $code; $i++) {
                if (Test-Path $script:CodeFile) {
                    $code = "$(Get-Content $script:CodeFile -Raw -ErrorAction SilentlyContinue)".Trim()
                }
                if (-not $code) { Start-Sleep -Milliseconds 150 }
            }
            if ($code) { Add-Log ("退出码: " + $code) }
            else { Add-Log '任务结束（退出码未记录，请看上面的输出）' }
            $script:Proc = $null
            $script:Paused = $false
            $BtnPause.Text = '暂停'
            $BtnPause.BackColor = [System.Drawing.Color]::FromArgb(240, 240, 240)
            Set-Busy $false
            $LogBox.BackColor = [System.Drawing.Color]::White
        }
    }
})

function Test-ComfyUp {
    try {
        Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8188/system_stats' -TimeoutSec 2 | Out-Null
        return $true
    } catch { return $false }
}

function Get-ComfyProcs {
    # 已经起来（含正在加载）的 ComfyUI 进程，避免重复开第二个抢显存
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
      Where-Object { $_.CommandLine -match 'main\.py' })
}

function Get-ComfyBat {
    $bat = Join-Path $Root '..\AutoLaunch_ComfyUI.bat'
    return $bat
}

function Start-ComfyBat {
    Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', ('"' + (Get-ComfyBat) + '"') -WindowStyle Minimized
}

function Wait-ComfyUp([int]$timeoutSec) {
    $t0 = Get-Date
    while (((Get-Date) - $t0).TotalSeconds -lt $timeoutSec) {
        [System.Windows.Forms.Application]::DoEvents()
        if (Test-ComfyUp) { return $true }
        Start-Sleep -Seconds 2
    }
    return (Test-ComfyUp)
}

function Test-PortOpen([int]$port) {
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $r = $c.BeginConnect('127.0.0.1', $port, $null, $null)
        if ($r.AsyncWaitHandle.WaitOne(400)) { return $c.Connected }
        return $false
    } catch { return $false } finally { $c.Close() }
}

function Stop-LMStudio {
    $killed = 0
    Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '(?i)lm.?studio' } | ForEach-Object {
        try { Stop-Process -Id $_.Id -Force; $killed++ } catch {}
    }
    if ($killed -eq 0) {
        Start-Process -FilePath 'taskkill.exe' -ArgumentList '/F','/IM','LM Studio.exe' -WindowStyle Hidden -Wait
    }
    Start-Sleep -Seconds 1
    Add-Log "已关闭 LM Studio（释放显存）。"
}

function Ensure-ComfyUI {
    if (Test-ComfyUp) { return $true }
    $procs = @(Get-ComfyProcs)
    if ($procs.Count -gt 0) {
        Add-Log ("ComfyUI 已经在启动中（PID " + (($procs | ForEach-Object ProcessId) -join ', ') + "），等它就绪，不再开第二个。")
    } else {
        Add-Log 'ComfyUI 未运行，正在后台启动（约 20~60 秒）...'
        Start-ComfyBat
    }
    for ($i = 0; $i -lt 60; $i++) {
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Seconds 2
        [System.Windows.Forms.Application]::DoEvents()
        if (Test-ComfyUp) { Add-Log 'ComfyUI 已就绪。'; return $true }
        if ($i % 5 -eq 0) { Add-Log ("等待 ComfyUI 启动... " + ($i * 2) + "s") }
    }
    Add-Log 'ComfyUI 启动超时：请看任务栏最小化的 ComfyUI_Engine 窗口里的报错。'
    [System.Windows.Forms.MessageBox]::Show('ComfyUI 启动超时。' + "`n`n" + '点任务栏里最小化的 ComfyUI_Engine 窗口能看到具体报错；' + "`n" + '也可以双击 ..\AutoLaunch_ComfyUI.bat 手动跑一次。')
    return $false
}

# ---------------- 配音引擎 / 音色 ----------------
$EdgeVoiceList = @(
    @('zh-CN-XiaoxiaoNeural', '晓晓（女·温柔）'),
    @('zh-CN-XiaoyiNeural', '晓伊（女·少女）'),
    @('zh-CN-YunxiNeural', '云希（男·年轻）'),
    @('zh-CN-YunyangNeural', '云扬（男·播音）'),
    @('zh-CN-YunjianNeural', '云健（男·浑厚）'),
    @('zh-CN-liaoning-XiaobeiNeural', '晓北（女·东北）')
)
$XfVoiceList = @(
    @('aisjinger', '小婧（女·年轻）'),
    @('xiaoyan', '小燕（女·通用）'),
    @('aisxping', '小萍（女·成熟）'),
    @('aisjiuxu', '小旭（男·沉稳）'),
    @('xiaofeng', '小峰（男·青年）'),
    @('aisbabyxu', '许小宝（童声）'),
    @('x4_lingxiaoxuan_oral', '聆小璇（超拟人·需开通）'),
    @('x4_lingfeizhe_oral', '聆飞哲（超拟人·需开通）')
)
$EdgeNarrList = @(
    @('zh-CN-YunjianNeural', '云健（男·浑厚）'),
    @('zh-CN-YunyangNeural', '云扬（男·播音）'),
    @('zh-CN-YunxiNeural', '云希（男·年轻）'),
    @('zh-CN-XiaoxiaoNeural', '晓晓（女·温柔）')
)
$XfNarrList = @(
    @('aisjiuxu', '小旭（男·沉稳）'),
    @('xiaofeng', '小峰（男·青年）'),
    @('xiaoyan', '小燕（女·通用）'),
    @('aisxping', '小萍（女·成熟）'),
    @('x4_lingfeizhe_oral', '聆飞哲（超拟人·需开通）')
)
$script:Engine = 'xfyun'
$script:VoiceIds = @()
$script:NarrIds = @()
$script:FemaleIds = @()
$script:TtsChoice = Join-Path $Root 'tts_choice.json'

function Get-EngineId {
    if ($CmbEngine.SelectedIndex -eq 1) { return 'edge' }
    return 'xfyun'
}

function Fill-VoiceCombos([string]$engine) {
    $script:Engine = $engine
    $vl = if ($engine -eq 'edge') { $EdgeVoiceList } else { $XfVoiceList }
    $nl = if ($engine -eq 'edge') { $EdgeNarrList } else { $XfNarrList }
    $CmbVoice.Items.Clear(); $CmbNarr.Items.Clear(); $CmbFemale.Items.Clear()
    $script:VoiceIds = @(); $script:NarrIds = @(); $script:FemaleIds = @()
    foreach ($v in $vl) {
        [void]$CmbVoice.Items.Add($v[1]); $script:VoiceIds += $v[0]
        [void]$CmbFemale.Items.Add($v[1]); $script:FemaleIds += $v[0]
    }
    foreach ($v in $nl) { [void]$CmbNarr.Items.Add($v[1]); $script:NarrIds += $v[0] }
    # 默认：台词=男主、旁白=男声、女主=女声
    if ($engine -eq 'edge') {
        Select-VoiceById 'zh-CN-YunxiNeural' $false
        Select-VoiceById 'zh-CN-YunjianNeural' $true
        $iF = 0
        for ($i = 0; $i -lt $script:FemaleIds.Count; $i++) { if ($script:FemaleIds[$i] -eq 'zh-CN-XiaoxiaoNeural') { $iF = $i } }
        $CmbFemale.SelectedIndex = $iF
    } else {
        Select-VoiceById 'aisjiuxu' $false
        Select-VoiceById 'aisjiuxu' $true
        $iF = 0
        for ($i = 0; $i -lt $script:FemaleIds.Count; $i++) { if ($script:FemaleIds[$i] -eq 'aisjinger') { $iF = $i } }
        $CmbFemale.SelectedIndex = $iF
    }
    if ($CmbVoice.SelectedIndex -lt 0) { $CmbVoice.SelectedIndex = 0 }
    if ($CmbNarr.SelectedIndex -lt 0) { $CmbNarr.SelectedIndex = 0 }
    if ($CmbFemale.SelectedIndex -lt 0) { $CmbFemale.SelectedIndex = 0 }
}

function Select-VoiceById([string]$id, [bool]$narrator) {
    $ids = if ($narrator) { $script:NarrIds } else { $script:VoiceIds }
    $cb = if ($narrator) { $CmbNarr } else { $CmbVoice }
    for ($i = 0; $i -lt $ids.Count; $i++) {
        if ($ids[$i] -eq $id) { $cb.SelectedIndex = $i; return }
    }
}

function Get-VoiceName {
    $i = $CmbVoice.SelectedIndex
    if ($i -ge 0 -and $i -lt $script:VoiceIds.Count) { return $script:VoiceIds[$i] }
    if ($script:Engine -eq 'edge') { return 'zh-CN-XiaoxiaoNeural' }
    return 'aisjinger'
}

function Get-FemaleVoice {
    $i = $CmbFemale.SelectedIndex
    if ($i -ge 0 -and $i -lt $script:FemaleIds.Count) { return $script:FemaleIds[$i] }
    if ($script:Engine -eq 'edge') { return 'zh-CN-XiaoxiaoNeural' }
    return 'aisjinger'
}

function Get-NarratorVoice {
    $i = $CmbNarr.SelectedIndex
    if ($i -ge 0 -and $i -lt $script:NarrIds.Count) { return $script:NarrIds[$i] }
    if ($script:Engine -eq 'edge') { return 'zh-CN-YunjianNeural' }
    return 'aisjiuxu'
}

function Save-TtsChoice {
    try {
        $o = [ordered]@{ engine = $script:Engine; voice = (Get-VoiceName); narrator = (Get-NarratorVoice) }
        ($o | ConvertTo-Json) | Set-Content -Path $script:TtsChoice -Encoding UTF8
    } catch {}
}

function Init-TtsUi {
    # 默认引擎读 config.json，其次看上次 GUI 里的选择（tts_choice.json）
    $engine = 'edge'
    $cfgPath = Join-Path $Root 'config.json'
    if (Test-Path $cfgPath) {
        try {
            $c = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($c.tts -and $c.tts.engine -eq 'xfyun') { $engine = 'xfyun' }
        } catch {}
    }
    $v = $null; $n = $null
    if (Test-Path $script:TtsChoice) {
        try {
            $j = Get-Content $script:TtsChoice -Raw -Encoding UTF8 | ConvertFrom-Json
            $engine = $(if ($j.engine -eq 'xfyun') { 'xfyun' } else { 'edge' })
            $v = $j.voice; $n = $j.narrator
        } catch {}
    }
    $CmbEngine.SelectedIndex = $(if ($engine -eq 'edge') { 1 } else { 0 })
    Fill-VoiceCombos $engine
    if ($v) { Select-VoiceById $v $false }
    if ($n) { Select-VoiceById $n $true }
}

function Invoke-PyWait([string[]]$pyArgs) {
    $argLine = ($pyArgs | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' }) -join ' '
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Py
    $psi.Arguments = $argLine
    $psi.WorkingDirectory = $Root
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    [void]$p.Start()
    $out = $p.StandardOutput.ReadToEnd()
    $err = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    return @{ code = $p.ExitCode; out = $out; err = $err }
}

function Start-GuardTask {
    try {
        schtasks.exe /Run /TN H3TempGuard 2>&1 | Out-Null
        return $true
    } catch { return $false }
}

function Ensure-Guard {
    # 计划任务是登录自启；这里再兜一层：发现温度数据过期就拉起来
    $stale = $true
    if (Test-Path $GuardState) {
        try {
            $j = Get-Content $GuardState -Raw -Encoding UTF8 | ConvertFrom-Json
            $stale = (((Get-Date) - [datetime]::Parse($j.ts)).TotalSeconds -gt 45)
        } catch {}
    }
    if ($stale) {
        if (Start-GuardTask) { Add-Log '温控守护未运行，已自动拉起。' }
        else { Add-Log '温控守护拉起失败，请以管理员运行 TempGuard\Restart-TempGuard.bat。' }
    }
}

function Get-QualityArgs {
    switch ($CmbQual.SelectedIndex) {
        1 { return @('--width', '896', '--height', '512', '--steps', '6') }
        2 { return @('--width', '1024', '--height', '576', '--steps', '8') }
        3 { return @('--width', '512', '--height', '768') }   # 竖屏 2:3，同像素
        4 { return @('--width', '576', '--height', '1024') }  # 竖屏 9:16，+50% 像素
        default { return @() }   # 横屏默认 768×512 / 4步
    }
}

# ---------------- 切割文章（独立对话框） ----------------
function Show-SplitNovelDialog([string]$initialFile) {
    $sdDlg = New-Object System.Windows.Forms.Form
    $sdDlg.Text = '切割文章（把长文按份数切成多个 txt）'
    $sdDlg.Size = New-Object System.Drawing.Size(640, 480)
    $sdDlg.StartPosition = 'CenterParent'
    $sdDlg.FormBorderStyle = 'FixedDialog'
    $sdDlg.MaximizeBox = $false
    $sdDlg.MinimizeBox = $false
    $sdDlg.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    $sdDlg.BackColor = [System.Drawing.Color]::FromArgb(245, 246, 250)

    $sdLblIn = New-Object System.Windows.Forms.Label
    $sdLblIn.Text = '文章 txt：'
    $sdLblIn.Location = New-Object System.Drawing.Point(14, 18)
    $sdLblIn.Size = New-Object System.Drawing.Size(110, 24)
    $sdDlg.Controls.Add($sdLblIn)

    $sdIn = New-Object System.Windows.Forms.TextBox
    $sdIn.Location = New-Object System.Drawing.Point(128, 16)
    $sdIn.Size = New-Object System.Drawing.Size(366, 28)
    $sdIn.Text = $initialFile
    $sdDlg.Controls.Add($sdIn)

    $sdBtnIn = New-Object System.Windows.Forms.Button
    $sdBtnIn.Text = '选择…'
    $sdBtnIn.Location = New-Object System.Drawing.Point(500, 14)
    $sdBtnIn.Size = New-Object System.Drawing.Size(106, 30)
    $sdDlg.Controls.Add($sdBtnIn)

    $sdLblParts = New-Object System.Windows.Forms.Label
    $sdLblParts.Text = '份数：'
    $sdLblParts.Location = New-Object System.Drawing.Point(14, 58)
    $sdLblParts.Size = New-Object System.Drawing.Size(110, 24)
    $sdDlg.Controls.Add($sdLblParts)

    $sdParts = New-Object System.Windows.Forms.NumericUpDown
    $sdParts.Location = New-Object System.Drawing.Point(128, 56)
    $sdParts.Size = New-Object System.Drawing.Size(90, 26)
    $sdParts.Minimum = 2
    $sdParts.Maximum = 50
    $sdParts.Value = 10
    $sdDlg.Controls.Add($sdParts)

    $sdPartsHint = New-Object System.Windows.Forms.Label
    $sdPartsHint.Text = '（2~50 份；选文件后自动按每份 500 字估）'
    $sdPartsHint.Location = New-Object System.Drawing.Point(226, 58)
    $sdPartsHint.Size = New-Object System.Drawing.Size(240, 24)
    $sdPartsHint.ForeColor = [System.Drawing.Color]::DimGray
    $sdDlg.Controls.Add($sdPartsHint)

    $sdLblOut = New-Object System.Windows.Forms.Label
    $sdLblOut.Text = '导出目录：'
    $sdLblOut.Location = New-Object System.Drawing.Point(14, 98)
    $sdLblOut.Size = New-Object System.Drawing.Size(110, 24)
    $sdDlg.Controls.Add($sdLblOut)

    $sdOut = New-Object System.Windows.Forms.TextBox
    $sdOut.Location = New-Object System.Drawing.Point(128, 96)
    $sdOut.Size = New-Object System.Drawing.Size(366, 28)
    if ($initialFile) { $sdOut.Text = (Split-Path -Parent $initialFile) }
    $sdDlg.Controls.Add($sdOut)

    $sdBtnOut = New-Object System.Windows.Forms.Button
    $sdBtnOut.Text = '选择…'
    $sdBtnOut.Location = New-Object System.Drawing.Point(500, 94)
    $sdBtnOut.Size = New-Object System.Drawing.Size(106, 30)
    $sdDlg.Controls.Add($sdBtnOut)

    $sdBtnGo = New-Object System.Windows.Forms.Button
    $sdBtnGo.Text = '开始切割'
    $sdBtnGo.Location = New-Object System.Drawing.Point(128, 132)
    $sdBtnGo.Size = New-Object System.Drawing.Size(150, 32)
    $sdBtnGo.BackColor = [System.Drawing.Color]::FromArgb(255, 230, 220)
    $sdDlg.Controls.Add($sdBtnGo)

    $sdBtnOpen = New-Object System.Windows.Forms.Button
    $sdBtnOpen.Text = '打开导出目录'
    $sdBtnOpen.Location = New-Object System.Drawing.Point(288, 132)
    $sdBtnOpen.Size = New-Object System.Drawing.Size(150, 32)
    $sdDlg.Controls.Add($sdBtnOpen)

    $sdLblList = New-Object System.Windows.Forms.Label
    $sdLblList.Text = '分卷列表（双击某一卷 = 拿它当脚本输入）'
    $sdLblList.Location = New-Object System.Drawing.Point(128, 170)
    $sdLblList.Size = New-Object System.Drawing.Size(478, 20)
    $sdLblList.ForeColor = [System.Drawing.Color]::DimGray
    $sdDlg.Controls.Add($sdLblList)

    $sdList = New-Object System.Windows.Forms.ListBox
    $sdList.Location = New-Object System.Drawing.Point(128, 192)
    $sdList.Size = New-Object System.Drawing.Size(478, 200)
    $sdList.HorizontalScrollbar = $true
    $sdDlg.Controls.Add($sdList)

    $sdStatus = New-Object System.Windows.Forms.Label
    $sdStatus.Location = New-Object System.Drawing.Point(128, 398)
    $sdStatus.Size = New-Object System.Drawing.Size(478, 24)
    $sdStatus.ForeColor = [System.Drawing.Color]::SeaGreen
    $sdStatus.Text = '选好文章和份数，点【开始切割】'
    $sdDlg.Controls.Add($sdStatus)

    # 分卷路径放 ArrayList：事件里只 Add/Clear（不重新赋值），闭包作用域才不会丢
    $sdFiles = New-Object System.Collections.ArrayList
    # 自动定份标志：true = 交给 split_novel.py 按 --chars-per-part 自动算份数；
    # 用户手动改过份数 NumericUpDown 就置 false（改用 --parts）。用 script 作用域
    # 是因为事件处理块里直接赋值只会写进处理块自己的子作用域。
    $script:sdAuto = $false

    # 统计字数并自动填份数：UTF-8（含 BOM）优先，失败回退 GBK。
    $sdCountChars = {
        param([string]$path)
        if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Leaf)) { return }
        try { $bytes = [System.IO.File]::ReadAllBytes($path) } catch { return }
        try {
            $enc = New-Object System.Text.UTF8Encoding($false, $true)
            $text = $enc.GetString($bytes)
        } catch {
            try { $text = [System.Text.Encoding]::GetEncoding(936).GetString($bytes) }
            catch { return }
        }
        $chars = ($text.Replace("`r`n", "`n")).Length
        if ($chars -le 0) { return }
        $auto = [Math]::Min(50, [Math]::Max(2, [int][Math]::Ceiling($chars / 500.0)))
        $sdParts.Value = $auto
        $script:sdAuto = $true
        $sdStatus.Text = "共 $chars 字 ≈ 自动 $auto 份（每份 500 字）；也可手动改份数。"
    }

    $sdBtnIn.Add_Click({
        $d = New-Object System.Windows.Forms.OpenFileDialog
        $d.Filter = '文本|*.txt;*.text;*.md|全部文件|*.*'
        if ($d.ShowDialog() -eq 'OK') {
            $sdIn.Text = $d.FileName
            if (-not $sdOut.Text -or -not (Test-Path $sdOut.Text)) { $sdOut.Text = (Split-Path -Parent $d.FileName) }
            & $sdCountChars $d.FileName
        }
    })

    $sdParts.Add_ValueChanged({ $script:sdAuto = $false })

    $sdBtnOut.Add_Click({
        $d = New-Object System.Windows.Forms.FolderBrowserDialog
        $d.Description = '选择分卷导出目录'
        if ($sdOut.Text -and (Test-Path $sdOut.Text)) { $d.SelectedPath = $sdOut.Text }
        if ($d.ShowDialog() -eq 'OK') { $sdOut.Text = $d.SelectedPath }
    })

    $sdBtnOpen.Add_Click({
        $dir = $sdOut.Text.Trim()
        if (-not $dir) { $dir = Split-Path -Parent $sdIn.Text.Trim() }
        if ($dir -and (Test-Path $dir)) { Start-Process explorer.exe -ArgumentList ('"' + $dir + '"') }
        else { [System.Windows.Forms.MessageBox]::Show('导出目录还不存在。', '打开导出目录') }
    })

    $sdBtnGo.Add_Click({
        $inp = $sdIn.Text.Trim()
        if (-not $inp -or -not (Test-Path $inp)) {
            [System.Windows.Forms.MessageBox]::Show('请先选择要切割的 txt 文章。', '切割文章'); return
        }
        $dir = $sdOut.Text.Trim()
        if (-not $dir) { $dir = Split-Path -Parent $inp; $sdOut.Text = $dir }
        if (-not (Test-Path $dir)) {
            try { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
            catch { [System.Windows.Forms.MessageBox]::Show('导出目录创建失败：' + $_.Exception.Message, '切割文章'); return }
        }
        $sp = Join-Path $Root 'split_novel.py'
        if (-not (Test-Path $sp)) {
            [System.Windows.Forms.MessageBox]::Show("找不到切割脚本：`n$sp`n`n请确认 split_novel.py 和本界面在同一个 pipeline 目录。", '切割文章'); return
        }
        $cnt = [int]$sdParts.Value
        $sdBtnGo.Enabled = $false; $sdBtnIn.Enabled = $false; $sdBtnOut.Enabled = $false
        $sdList.Items.Clear(); $sdFiles.Clear()
        if ($script:sdAuto) { $sdStatus.Text = "自动按每份 500 字切割，文章大时要等一会儿…" }
        else { $sdStatus.Text = "正在切割（$cnt 份），文章大时要等一会儿…" }
        $sdStatus.ForeColor = [System.Drawing.Color]::DarkOrange
        [System.Windows.Forms.Application]::DoEvents()
        try {
            if ($script:sdAuto) {
                $r = Invoke-PyWait @('split_novel.py', '--input', $inp, '--chars-per-part', '500', '--outdir', $dir)
            } else {
                $r = Invoke-PyWait @('split_novel.py', '--input', $inp, '--parts', "$cnt", '--outdir', $dir)
            }
            if ($r.out) { Add-Log $r.out.TrimEnd() }
            if ($r.code -eq 0) {
                $files = @(Get-ChildItem -Path $dir -Filter '*.txt' -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -match '（\d+）' -or $_.Name -match '\(\d+\)' } |
                    Sort-Object { if ($_.Name -match '(\d+)') { [int]$Matches[1] } else { [int]::MaxValue } })
                foreach ($f in $files) { [void]$sdList.Items.Add($f.Name); [void]$sdFiles.Add($f.FullName) }
                if ($files.Count -gt 0) {
                    $sdStatus.Text = "完成：$($files.Count) 份，已列在下面（双击选用）。"
                    $sdStatus.ForeColor = [System.Drawing.Color]::SeaGreen
                } else {
                    $sdStatus.Text = '脚本跑完了，但目录里没找到 *（*）.txt，看看日志。'
                    $sdStatus.ForeColor = [System.Drawing.Color]::DarkOrange
                }
            } else {
                $msg = ($r.err + "`r`n" + $r.out).Trim()
                if (-not $msg) { $msg = '（脚本没有任何输出）' }
                $sdStatus.Text = '切割失败：' + ($msg -replace "`r?`n", ' ')
                $sdStatus.ForeColor = [System.Drawing.Color]::Red
                [System.Windows.Forms.MessageBox]::Show($msg, '切割失败')
            }
        } catch {
            $sdStatus.Text = '切割失败：' + $_.Exception.Message
            $sdStatus.ForeColor = [System.Drawing.Color]::Red
            [System.Windows.Forms.MessageBox]::Show('切割失败：' + $_.Exception.Message, '切割失败')
        } finally {
            $sdBtnGo.Enabled = $true; $sdBtnIn.Enabled = $true; $sdBtnOut.Enabled = $true
        }
    })

    $sdList.Add_DoubleClick({
        $i = $sdList.SelectedIndex
        if ($i -lt 0 -or $i -ge $sdFiles.Count) { return }
        $pick = [string]$sdFiles[$i]
        $TxtNovel.Text = $pick
        $NovelStatus.Text = '已选第 ' + ($i + 1) + ' 份：' + (Split-Path -Leaf $pick)
        Add-Log ('已选用分卷：' + $pick)
        $sdDlg.Close()
    })

    # 打开对话框时若带了初始文件，也先统计一遍字数。
    & $sdCountChars $initialFile

    [void]$sdDlg.ShowDialog($Form)
    $sdDlg.Dispose()
}

# ---------------- actions ----------------
$BtnImport.Add_Click({
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Filter = '图片|*.png;*.jpg;*.jpeg;*.webp'
    $dlg.Multiselect = $true
    $dlg.Title = '导入参考图（第1张=女主 hero，第2张=男主 hero2）'
    if ($dlg.ShowDialog() -eq 'OK') {
        $names = @()
        for ($i = 0; $i -lt $dlg.FileNames.Count; $i++) {
            if ($i -ge 2) { break }
            $tag = if ($i -eq 0) { 'hero' } else { 'hero2' }
            $dst = Join-Path $Root ("refs\" + $tag + ".png")
            try {
                Copy-Item $dlg.FileNames[$i] $dst -Force
                Copy-Item $dlg.FileNames[$i] ((Join-Path $Root '..\ComfyUI\input') + '\novel_ref_' + $tag + '.png') -Force
                $names += ("refs\" + $tag + ".png")
            } catch {
                [System.Windows.Forms.MessageBox]::Show('导入失败：' + $_.Exception.Message)
            }
        }
        if ($dlg.FileNames.Count -gt 2) { Add-Log '最多只用前两张参考图（第三个角色容易脸盲）。' }
        $RefStatus.Text = '已导入：' + ($names -join '  +  ')
        Add-Log ('参考图已导入: ' + ($names -join ', '))
    }
})

$Preset.Add_SelectedIndexChanged({
    switch ($Preset.SelectedIndex) {
        0 { $TxtDesc.Text = 'character reference sheet, the same 22-year-old Chinese woman in every view, long black hair, pale blue silk hanfu with silver embroidery, front view, full body, neutral expression, plain light grey background, consistent face and outfit, soft studio lighting, photorealistic, sharp focus' }
        1 { $TxtDesc.Text = 'character reference sheet, the same 24-year-old Chinese woman in every view, shoulder-length black hair, white cotton shirt and dark trousers, front view, full body, neutral expression, plain grey background, consistent face and outfit, soft studio lighting, photorealistic, sharp focus' }
        2 { $TxtDesc.Text = 'character reference sheet, the same 26-year-old Chinese man in every view, short black hair, black embroidered robe, front view, full body, neutral expression, plain grey background, consistent face and outfit, soft studio lighting, photorealistic, sharp focus' }
    }
})

$BtnGenRef.Add_Click({
    $desc = $TxtDesc.Text.Trim()
    if (-not $desc) { [System.Windows.Forms.MessageBox]::Show('请先填写人物描述，或点“导入已有照片”。'); return }
    if (-not (Ensure-ComfyUI)) { return }
    Start-Py @('make_character_ref.py', '--name', 'hero', '--prompt', $desc) '生成角色参考图'
    $RefStatus.Text = '生成中，完成后会出现在 refs\hero.png'
})

$BtnPickNovel.Add_Click({
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Filter = '文本|*.txt;*.text;*.md|全部文件|*.*'
    if ($dlg.ShowDialog() -eq 'OK') {
        $TxtNovel.Text = $dlg.FileName
        $dst = Join-Path (Split-Path -Parent $dlg.FileName) 'shots.json'
        $NovelStatus.Text = '转换后将保存到：' + $dst
    }
})

$BtnNovel2Json.Add_Click({
    $novel = $TxtNovel.Text.Trim()
    if (-not $novel -or -not (Test-Path $novel)) {
        [System.Windows.Forms.MessageBox]::Show('请先点“导入小说文本…”选择一个 txt 文件。'); return
    }
    $dst = Join-Path (Split-Path -Parent $novel) 'shots.json'
    $TxtShots.Text = $dst
    $NovelStatus.Text = '转换中，请看下方日志…'
    $JsonPrg.Value = 0
    $LblProg.Text = 'JSON 转换中…'
    $Status.Text = '小说转JSON：准备中…'
    $Status.ForeColor = [System.Drawing.Color]::DarkOrange
    Start-Py @('text_to_json.py', '--input', $novel, '--out', $dst) '小说转JSON'
})

$BtnLaunchLM.Add_Click({
    $backend = 'LM Studio'
    if ($CmbBackend.SelectedIndex -ge 0) { $backend = [string]$CmbBackend.Items[$CmbBackend.SelectedIndex] }
    if ($backend -eq 'Ollama') {
        try {
            Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
            Add-Log '已启动 Ollama 服务（窗口隐藏），等它就绪后再点【一键转JSON】。'
            $Status.Text = '已启动 Ollama，等它就绪后再点【一键转JSON】'
            $Status.ForeColor = [System.Drawing.Color]::DarkOrange
        } catch {
            [System.Windows.Forms.MessageBox]::Show('启动 Ollama 失败：' + $_.Exception.Message + "`n`n请确认已安装 Ollama 并加入 PATH。", '启动 Ollama')
        }
        return
    }
    $lm = $env:LMSTUDIO_PATH
if (-not $lm) { $lm = 'C:\Program Files\LM Studio\LM Studio.exe' }
    if (-not (Test-Path $lm)) {
        [System.Windows.Forms.MessageBox]::Show("没找到 LM Studio：`n$lm`n`n请确认安装路径，或手动启动后再点【一键转JSON】。", '启动 LM Studio')
        return
    }
    try {
        Start-Process -FilePath $lm
        Add-Log '已启动 LM Studio（模型首次加载要几十秒）。'
        $Status.Text = '已启动 LM Studio，等它就绪后再点【一键转JSON】'
        $Status.ForeColor = [System.Drawing.Color]::DarkOrange
    } catch {
        [System.Windows.Forms.MessageBox]::Show('启动失败：' + $_.Exception.Message, '启动 LM Studio')
    }
})

$BtnSplitNovel.Add_Click({
    Show-SplitNovelDialog ($TxtNovel.Text.Trim())
})

$BtnPickShots.Add_Click({
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Filter = 'JSON|*.json'
    $dlg.InitialDirectory = $Root
    if ($dlg.ShowDialog() -eq 'OK') { $TxtShots.Text = $dlg.FileName }
})

$BtnBatch.Add_Click({
    $shots = $TxtShots.Text.Trim()
    if (-not (Test-Path $shots)) {
        if (Test-Path (Join-Path $Root 'shots.json')) { $shots = Join-Path $Root 'shots.json'; $TxtShots.Text = $shots }
        else {
            Copy-Item (Join-Path $Root 'shots.example.json') (Join-Path $Root 'shots.json') -Force
            $shots = Join-Path $Root 'shots.json'; $TxtShots.Text = $shots
            Add-Log '已从 shots.example.json 复制出 shots.json'
        }
    }
    # —— 显存互斥检查：LM Studio / Ollama 还开着就警告 ——
    if (Test-PortOpen 1234) {
        $r = [System.Windows.Forms.MessageBox]::Show(
            "检测到大模型服务（LM Studio 端口1234）仍在运行！`n`n视频生成会占满 20G 显存，两者同时开必定爆显存。`n`n建议：点【是】自动关闭 LM Studio，再开始生成。`n（选【否】则继续，但可能 OOM 崩溃）",
            '⚠ 显存爆炸警告', 'YesNo', 'Warning', 'Button1')
        if ($r -eq 'Yes') { Stop-LMStudio }
    }
    # —— 进度条初始化：读镜头总数 ——
    $script:BatchTotal = 0
    $script:BatchOutDir = $null
    try {
        $j = Get-Content $shots -Raw -Encoding UTF8 | ConvertFrom-Json
        $n = 0
        if ($j.shots) {
            $n = @($j.shots).Count
        } elseif ($j.blocks) {
            # 分块分镜稿：{"blocks":[{"shots":[...]}, ...]}
            foreach ($b in @($j.blocks)) { if ($b.shots) { $n += @($b.shots).Count } }
        }
        $script:BatchTotal = $n
        if ($j.project) { $script:BatchOutDir = Join-Path $OutRoot $j.project }
        if ($n -gt 0) {
            Add-Log ("进度监控：共 $n 个镜头，输出目录 " + $script:BatchOutDir)
        } else {
            Add-Log '警告：这个 JSON 里没有 shots / blocks 镜头列表，run_batch 会提示格式不对。'
        }
    } catch { Add-Log '读取 shots.json 失败（不是合法 JSON？），进度条不可用。' }
    $PrgBar.Value = 0
    $LblProg.Text = "已生成 0 / $($script:BatchTotal)"
    $a = @('run_batch.py', '--shots', $shots) + (Get-QualityArgs)
    if ($ChkOverwrite.Checked) { $a += '--overwrite' }
$chainCtx = 22
try { $cv = [int]$NudChainCtx.Value; if ($cv -ge 5 -and $cv -le 56) { $chainCtx = $cv } } catch { }
if ($ChkChain.Checked) { $a += @('--chain', '--chain-context', [string]$chainCtx) }
    if ($CmbProfile.SelectedItem) { $a += @('--profile', [string]$CmbProfile.SelectedItem) }
    if ($ChkKeepLoaded.Checked) { $a += '--keep-loaded' }
    if ($ChkNoFaceGuard.Checked) { $a += '--no-face-guard' }
    if ($ChkAllowBig.Checked) { $a += '--allow-big-batch' }
    $slaVal = '0.85'
    try { $sv = ([string]$TxtSla.Text).Trim(); if ($sv -ne '') { $parsed = [double]$sv; if ($parsed -gt 0) { $slaVal = $sv } } } catch { }
    if ($ChkSla.Checked) { $a += @('--sla', $slaVal) }
    if ($ChkFa.Checked) { $a += @('--rdna3fa') }
    if ($script:BatchTotal -gt 0) {
        $cap = $script:MaxBatch5s
        if ($j -and $j.shots) {
            $durs = @($j.shots | ForEach-Object { [double]$_.duration })
            if ($durs.Count -gt 0 -and (($durs | Measure-Object -Minimum).Minimum -lt 4.5)) { $cap = $script:MaxBatchShort }
        }
        if ($script:BatchTotal -gt $cap) {
            $ans = [System.Windows.Forms.MessageBox]::Show("本批 $($script:BatchTotal) 镜；按当前时长规则最多 $cap 镜/批。只跑前 $cap 镜？", '批次保护', 'YesNo', 'Warning')
            if ($ans -ne 'Yes') { return }
            $a += @('--start', '1', '--end', "$cap")
        }
    }
    if (-not (Ensure-ComfyUI)) { return }
    Start-Py $a '批量生成视频'
})

$BtnComfy.Add_Click({
    if (Test-ComfyUp) {
        Add-Log 'ComfyUI 已经在运行（端口 8188），直接打开界面，不重复启动。'
        Start-Process 'http://127.0.0.1:8188'
        return
    }
    $procs = @(Get-ComfyProcs)
    if ($procs.Count -gt 1) {
        Add-Log ("注意：已有 " + $procs.Count + " 个 ComfyUI 进程（PID " + (($procs | ForEach-Object ProcessId) -join ', ') + "），多余的会白占内存，建议只留一个。")
    }
    if ($procs.Count -ge 1) {
        Add-Log ("ComfyUI 正在启动中（PID " + (($procs | ForEach-Object ProcessId) -join ', ') + "），等端口就绪...")
    } else {
        Start-ComfyBat
        Add-Log '已启动 ComfyUI（窗口最小化在任务栏）。首次加载模型要 30~60 秒，起不来时点开那个窗口看报错。'
    }
    $Status.Text = '等待 ComfyUI 就绪…'
    $Status.ForeColor = [System.Drawing.Color]::DarkOrange
    if (Wait-ComfyUp 100) {
        Add-Log 'ComfyUI 已就绪，正在打开界面。'
        Start-Process 'http://127.0.0.1:8188'
        $Status.Text = 'ComfyUI 已就绪'
        $Status.ForeColor = [System.Drawing.Color]::SeaGreen
    } else {
        Add-Log '超时：ComfyUI 没起来。点任务栏最小化的 ComfyUI_Engine 窗口看报错（常见：显存被占 / 端口被占 / 模型加载失败）。'
        $Status.Text = 'ComfyUI 启动超时'
        $Status.ForeColor = [System.Drawing.Color]::Red
        [System.Windows.Forms.MessageBox]::Show('ComfyUI 在 100 秒内没起来。' + "`n`n" + '点任务栏里最小化的 ComfyUI_Engine 窗口看报错；' + "`n" + '或双击 ..\AutoLaunch_ComfyUI.bat 手动运行。')
    }
})

$BtnAssemble.Add_Click({
    $shots = $TxtShots.Text.Trim()
    if (-not (Test-Path $shots)) { [System.Windows.Forms.MessageBox]::Show('请先选择 shots.json'); return }
    $a = @('assemble.py', '--shots', $shots)
    if ($ChkBurn.Checked) { $a += '--burn' }
    if ($ChkTTS.Checked) {
        $a += '--tts'
        $a += @('--tts-engine', (Get-EngineId), '--tts-voice', (Get-VoiceName), '--narrator-voice', (Get-NarratorVoice), '--female-voice', (Get-FemaleVoice))
        Save-TtsChoice
    }
    Start-Py $a '拼接视频 + 字幕 + 配音'
})

$CmbEngine.Add_SelectedIndexChanged({
    if ($script:VoiceIds.Count -eq 0) { return }
    $e = Get-EngineId
    if ($e -ne $script:Engine) {
        Fill-VoiceCombos $e
        Save-TtsChoice
        Add-Log ("配音引擎切换为：" + $(if ($e -eq 'xfyun') { '讯飞语音合成' } else { 'Edge-TTS' }))
    }
})

$BtnPreview.Add_Click({
    $engine = Get-EngineId
    $voice = Get-VoiceName
    $out = Join-Path $env:TEMP ('tts_preview_' + $voice + '.mp3')
    Remove-Item $out -Force -ErrorAction SilentlyContinue
    $BtnPreview.Enabled = $false
    $Status.Text = "正在合成试听：$engine / $voice ..."
    $Status.ForeColor = [System.Drawing.Color]::DarkOrange
    [System.Windows.Forms.Application]::DoEvents()
    try {
        $r = Invoke-PyWait @('preview_tts.py', '--engine', $engine, '--voice', $voice, '--out', $out)
        if ($r.code -eq 0 -and (Test-Path $out)) {
            Start-Process -FilePath $out
            Add-Log ("试听：$engine / $voice （" + [math]::Round((Get-Item $out).Length / 1KB) + " KB）")
        } else {
            $msg = ($r.err + "`r`n" + $r.out).Trim()
            Add-Log ("试听失败：" + ($msg -replace "`r?`n", ' '))
            [System.Windows.Forms.MessageBox]::Show($msg, '配音试听失败')
        }
    } catch {
        [System.Windows.Forms.MessageBox]::Show('试听失败：' + $_.Exception.Message, '配音试听失败')
    } finally {
        $BtnPreview.Enabled = $true
        $Status.Text = '就绪'
        $Status.ForeColor = [System.Drawing.Color]::DimGray
    }
})

$BtnFaceCheck.Add_Click({
    $shots = $TxtShots.Text.Trim()
    if (-not (Test-Path $shots)) { [System.Windows.Forms.MessageBox]::Show('请先选择 shots.json'); return }
    $proj = ''
    try {
        $j = Get-Content $shots -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($j.project) { $proj = [string]$j.project }
    } catch {}
    if (-not $proj) {
        [System.Windows.Forms.MessageBox]::Show('这个 shots.json 里没有 project 字段，定位不到输出目录。')
        return
    }
    $dir = Join-Path $OutRoot $proj
    if (-not (Test-Path $dir)) {
        [System.Windows.Forms.MessageBox]::Show("还没生成过这个项目：`n$dir")
        return
    }
    Add-Log "==== 人脸体检：$proj ===="
    $BtnFaceCheck.Enabled = $false
    $Status.Text = '正在检查人脸稳定性…'
    $Status.ForeColor = [System.Drawing.Color]::DarkOrange
    [System.Windows.Forms.Application]::DoEvents()
    try {
        $r = Invoke-PyWait @('check_faces.py', '--dir', $dir)
        if ($r.out) { Add-Log $r.out.TrimEnd() }
        if ($r.code -ne 0) {
            Add-Log ('体检失败：' + ($r.err -replace "`r?`n", ' '))
            [System.Windows.Forms.MessageBox]::Show($r.err, '人脸体检失败')
        } else {
            $Status.Text = '人脸体检完成（低于 65 分的镜头建议换 seed 重跑）'
            $Status.ForeColor = [System.Drawing.Color]::SeaGreen
        }
    } catch {
        [System.Windows.Forms.MessageBox]::Show('体检失败：' + $_.Exception.Message, '人脸体检失败')
    } finally {
        $BtnFaceCheck.Enabled = $true
    }
})

$BtnOpenOut.Add_Click({
    try {
        Start-Process explorer.exe -ArgumentList ('"' + $OutRoot + '"')
    } catch {
        Add-Log ('打开目录失败：' + $_.Exception.Message)
    }
})

$BtnPause.Add_Click({
    if (-not $script:Proc -or $script:Proc.HasExited) { return }
    $targetPid = $script:Proc.Id
    if (-not $script:Paused) {
        if (Suspend-Proc $targetPid) {
            $script:Paused = $true
            $BtnPause.Text = '继续'
            $BtnPause.BackColor = [System.Drawing.Color]::FromArgb(255, 245, 200)
            $Status.Text = '已暂停：当前镜头会自己跑完，之后不再开新镜头'
            $Status.ForeColor = [System.Drawing.Color]::DarkGoldenrod
            Add-Log '==== 已暂停（进程挂起）。点【继续】恢复，点【放弃任务】立即停止 ===='
        } else {
            [System.Windows.Forms.MessageBox]::Show('暂停失败（可能权限不足）。可改用【放弃任务】。')
        }
    } else {
        if (Resume-Proc $targetPid) {
            $script:Paused = $false
            $BtnPause.Text = '暂停'
            $BtnPause.BackColor = [System.Drawing.Color]::FromArgb(240, 240, 240)
            $Status.Text = '任务运行中，请等待…'
            $Status.ForeColor = [System.Drawing.Color]::DarkOrange
            Add-Log '==== 已继续 ===='
        } else {
            [System.Windows.Forms.MessageBox]::Show('恢复失败，请用任务管理器结束 python 进程后重跑。')
        }
    }
})

$BtnAbort.Add_Click({
    if (-not $script:Proc -or $script:Proc.HasExited) { return }
    $r = [System.Windows.Forms.MessageBox]::Show(
        '确定放弃当前任务？' + "`n`n" + '· 已完成的镜头都会保留' + "`n" + '· 正在生成的那一镜会作废' + "`n" + '· 会同时中断 ComfyUI 的当前任务以释放显存',
        '确认放弃', 'YesNo', 'Warning', 'Button2')
    if ($r -ne 'Yes') { return }
    if ($script:Paused) { [void](Resume-Proc $script:Proc.Id); $script:Paused = $false }
    try {
        Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8188/interrupt' -Method POST -Body '{}' `
            -ContentType 'application/json' -TimeoutSec 5 | Out-Null
        Add-Log '已通知 ComfyUI 中断当前镜头（释放显存）'
    } catch { Add-Log 'ComfyUI 中断请求失败（可能本来就空闲）' }
    try { Stop-Process -Id $script:Proc.Id -Force; Add-Log '已终止批处理进程' } catch {}
    $script:Proc = $null
    $script:Paused = $false
    $BtnPause.Text = '暂停'
    $BtnPause.BackColor = [System.Drawing.Color]::FromArgb(240, 240, 240)
    $LogBox.BackColor = [System.Drawing.Color]::White
    Set-Busy $false
    Add-Log '==== 任务已放弃 ===='
})

$BtnGuardLog.Add_Click({
    $log = Join-Path $GuardDir 'guard.log'
    if (Test-Path $log) { Start-Process notepad.exe -ArgumentList ('"' + $log + '"') }
    else { [System.Windows.Forms.MessageBox]::Show('还没有温控日志。请先以管理员运行 TempGuard\Test-Temperature.bat 做一次自检。') }
})

# ================= 界面缩放（1K/2K/4K） =================
# 记录 1K 基准下的界面基准：每个控件的原始 Bounds 与字号，缩放时按系数等比放大。
$script:UiBase = @{}
$script:UiBaseForm = $null
$script:UiPreset = '1K'
$script:UiScaleApplying = $false

# 递归收集 root 内的所有子控件（含嵌套容器中的控件）。
function Get-UiDescendants([System.Windows.Forms.Control]$root) {
    foreach ($child in $root.Controls) {
        $child
        Get-UiDescendants $child
    }
}

# 在 1K 基准下抓取整个窗口的控件几何与字号，作为缩放的参照原点。
function Capture-UiBase {
    $script:UiBase = @{}
    $script:UiBaseForm = $Form.ClientSize
    $script:UiBaseAutoScroll = $Form.AutoScrollMinSize
    foreach ($child in (Get-UiDescendants $Form)) {
        $script:UiBase[$child] = @{ B = $child.Bounds; F = $child.Font.Size }
    }
}

# 预设档位 -> 缩放系数：1K=0.90、2K=1.15、4K=1.35，未知档位回落到 0.90。
function Get-PresetFactor([string]$presetName) {
    switch ($presetName) { '2K' { 1.15 } '4K' { 1.35 } default { 0.90 } }
}

# 按档位等比缩放所有控件的坐标/尺寸/字号，并同步窗口客户区大小。
function Apply-UiScale([string]$preset) {
    if ($script:UiBase.Count -eq 0) { Capture-UiBase }
    if ($preset -notin @('1K','2K','4K')) { $preset = '1K' }
    $scale = Get-PresetFactor $preset
    # 以屏幕工作区为上限夹取，保证缩放后的窗口不超出可用区域。
    $workArea = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    $maxScale = [Math]::Min(($workArea.Width - 40) / $script:UiBaseForm.Width, ($workArea.Height - 60) / $script:UiBaseForm.Height)
    if ($scale -gt $maxScale) { $scale = [Math]::Max(0.75, $maxScale) }
    $Form.SuspendLayout()
    foreach ($child in $script:UiBase.Keys) {
        $baseRect = $script:UiBase[$child].B
        $baseFontSize = $script:UiBase[$child].F
        $child.Location = New-Object System.Drawing.Point([int]($baseRect.X * $scale), [int]($baseRect.Y * $scale))
        $child.Size = New-Object System.Drawing.Size([Math]::Max(8, [int]($baseRect.Width * $scale)), [Math]::Max(8, [int]($baseRect.Height * $scale)))
        if ($child.Font -and $baseFontSize -gt 0) {
            $child.Font = New-Object System.Drawing.Font($child.Font.FontFamily, [float]($baseFontSize * $scale), $child.Font.Style)
        }
    }
$Form.ClientSize = New-Object System.Drawing.Size([int]($script:UiBaseForm.Width * $scale), [int]($script:UiBaseForm.Height * $scale))
    $Form.AutoScrollMinSize = New-Object System.Drawing.Size([int]($script:UiBaseAutoScroll.Width * $scale), [int]($script:UiBaseAutoScroll.Height * $scale))
    $Form.ResumeLayout($true)
    $script:UiPreset = $preset
    # 同步中部下拉框显示（加锁，避免 SelectedIndexChanged 回调递归调用本函数）
    $script:UiScaleApplying = $true
    try {
        $itemIndex = $CmbUiScale.Items.IndexOf($preset)
        if ($itemIndex -ge 0) { $CmbUiScale.SelectedIndex = $itemIndex }
    } catch {} finally { $script:UiScaleApplying = $false }
    # 把当前档位写入 ui_scale.txt，供下次启动时恢复。
    try { Set-Content -Path (Join-Path $Root 'ui_scale.txt') -Value $preset -Encoding ASCII } catch {}
}

# 启动时先抓取 1K 基准，再按已保存的档位（缺失或非法时按屏幕宽度自动选档）应用缩放。
Capture-UiBase
$savedPreset = ''
try { if (Test-Path (Join-Path $Root 'ui_scale.txt')) { $savedPreset = (Get-Content (Join-Path $Root 'ui_scale.txt') -Raw).Trim() } } catch {}
if ($savedPreset -notin @('1K','2K','4K')) {
    # 文件缺失或内容非法时，按屏幕宽度自动推断档位。
    $workArea = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    if ($workArea.Width -lt 2200) { $savedPreset = '1K' }
    elseif ($workArea.Width -lt 3200) { $savedPreset = '2K' }
    else { $savedPreset = '4K' }
}
Apply-UiScale $savedPreset

$script:Timer.Start()
Init-TtsUi
Ensure-Guard
[void]$Form.ShowDialog()
