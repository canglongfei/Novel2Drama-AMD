# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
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
if (-not (Test-Path $Py)) { $Py = 'G:\ComfyUI\ai\python_embeded\python.exe' }
$ShotsDefault = Join-Path $Root 'shots.json'
$OutRoot = 'G:\ComfyUI\ai\ComfyUI\output\novel'
$GuardDir = 'G:\ComfyUI\ai\TempGuard'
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
$Form.Text = '小说转短剧全自动流水线 (AMD 7900XT 专属优化版)'
$Form.Size = New-Object System.Drawing.Size(980, 968)
$Form.StartPosition = 'CenterScreen'
$Form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
$Form.BackColor = [System.Drawing.Color]::FromArgb(245, 246, 250)

$Title = New-Object System.Windows.Forms.Label
$Title.Text = '小说转短剧全自动流水线 (AMD 7900XT 专属优化版)'
$Title.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 16, [System.Drawing.FontStyle]::Bold)
$Title.Location = New-Object System.Drawing.Point(20, 12)
$Title.Size = New-Object System.Drawing.Size(500, 36)
$Form.Controls.Add($Title)

$Credits = New-Object System.Windows.Forms.Label
$Credits.Text = '优化与整合：B站：弑神者十香，github：canglongfei'
$Credits.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 8)
$Credits.Location = New-Object System.Drawing.Point(20, 904)
$Credits.Size = New-Object System.Drawing.Size(460, 20)
$Credits.ForeColor = [System.Drawing.Color]::DimGray
$Form.Controls.Add($Credits)

$Hint = New-Object System.Windows.Forms.Label
$Hint.Text = '① 准备参考图  ② 导入小说一键转JSON  ③ 批量生成  ④ 拼接+字幕+配音'
$Hint.Location = New-Object System.Drawing.Point(22, 50)
$Hint.Size = New-Object System.Drawing.Size(700, 24)
$Hint.ForeColor = [System.Drawing.Color]::DimGray
$Form.Controls.Add($Hint)

# ---------------- character reference ----------------
$G1 = New-Object System.Windows.Forms.GroupBox
$G1.Text = '① 角色参考图（可导入多张：女主 hero.png + 男主 hero2.png）'
$G1.Location = New-Object System.Drawing.Point(20, 80)
$G1.Size = New-Object System.Drawing.Size(930, 150)
$Form.Controls.Add($G1)

$LblDesc = New-Object System.Windows.Forms.Label
$LblDesc.Text = '人物描述（英文）：'
$LblDesc.Location = New-Object System.Drawing.Point(15, 28)
$LblDesc.Size = New-Object System.Drawing.Size(130, 24)
$G1.Controls.Add($LblDesc)

$TxtDesc = New-Object System.Windows.Forms.TextBox
$TxtDesc.Location = New-Object System.Drawing.Point(150, 26)
$TxtDesc.Size = New-Object System.Drawing.Size(755, 28)
$TxtDesc.Text = 'character reference sheet, the same 22-year-old Chinese woman in every view, long black hair, pale blue silk hanfu with silver embroidery, front view, full body, neutral expression, plain light grey background, consistent face and outfit, soft studio lighting, photorealistic, sharp focus'
$G1.Controls.Add($TxtDesc)

$Preset = New-Object System.Windows.Forms.ComboBox
$Preset.Location = New-Object System.Drawing.Point(150, 62)
$Preset.Size = New-Object System.Drawing.Size(300, 28)
$Preset.DropDownStyle = 'DropDownList'
[void]$Preset.Items.Add('古装女主（蓝衣）')
[void]$Preset.Items.Add('现代女主（白衬衫）')
[void]$Preset.Items.Add('古装男主（黑衣）')
[void]$Preset.Items.Add('自定义（使用上面文字）')
$Preset.SelectedIndex = 0
$G1.Controls.Add($Preset)

$BtnImport = New-Object System.Windows.Forms.Button
$BtnImport.Text = '导入已有照片…（可多选）'
$BtnImport.Location = New-Object System.Drawing.Point(470, 60)
$BtnImport.Size = New-Object System.Drawing.Size(180, 32)
$G1.Controls.Add($BtnImport)

$BtnGenRef = New-Object System.Windows.Forms.Button
$BtnGenRef.Text = '按描述生成参考图'
$BtnGenRef.Location = New-Object System.Drawing.Point(660, 60)
$BtnGenRef.Size = New-Object System.Drawing.Size(170, 32)
$BtnGenRef.BackColor = [System.Drawing.Color]::FromArgb(220, 235, 255)
$G1.Controls.Add($BtnGenRef)

$RefStatus = New-Object System.Windows.Forms.Label
$RefStatus.Location = New-Object System.Drawing.Point(150, 100)
$RefStatus.Size = New-Object System.Drawing.Size(650, 24)
$RefStatus.ForeColor = [System.Drawing.Color]::SeaGreen
$RefStatus.Text = '当前参考图：refs\hero.png'
$G1.Controls.Add($RefStatus)

# ---------------- novel -> json ----------------
$GN = New-Object System.Windows.Forms.GroupBox
$GN.Text = '② 导入小说转脚本（本地大模型自动拆分镜，生成 shots.json）'
$GN.Location = New-Object System.Drawing.Point(20, 240)
$GN.Size = New-Object System.Drawing.Size(930, 120)
$Form.Controls.Add($GN)

$TxtNovel = New-Object System.Windows.Forms.TextBox
$TxtNovel.Location = New-Object System.Drawing.Point(15, 30)
$TxtNovel.Size = New-Object System.Drawing.Size(650, 28)
$TxtNovel.Text = ''
$GN.Controls.Add($TxtNovel)

$BtnPickNovel = New-Object System.Windows.Forms.Button
$BtnPickNovel.Text = '导入小说文本…'
$BtnPickNovel.Location = New-Object System.Drawing.Point(675, 28)
$BtnPickNovel.Size = New-Object System.Drawing.Size(150, 32)
$GN.Controls.Add($BtnPickNovel)

$BtnNovel2Json = New-Object System.Windows.Forms.Button
$BtnNovel2Json.Text = '一键转JSON'
$BtnNovel2Json.Location = New-Object System.Drawing.Point(15, 68)
$BtnNovel2Json.Size = New-Object System.Drawing.Size(170, 34)
$BtnNovel2Json.BackColor = [System.Drawing.Color]::FromArgb(255, 230, 220)
$GN.Controls.Add($BtnNovel2Json)

$LblLlm = New-Object System.Windows.Forms.Label
$LblLlm.Text = '先启动 LM Studio(1234) 或 Ollama(11434)，模型自动探测'
$LblLlm.Location = New-Object System.Drawing.Point(200, 74)
$LblLlm.Size = New-Object System.Drawing.Size(560, 24)
$LblLlm.ForeColor = [System.Drawing.Color]::DimGray
$GN.Controls.Add($LblLlm)

$NovelStatus = New-Object System.Windows.Forms.Label
$NovelStatus.Location = New-Object System.Drawing.Point(200, 95)
$NovelStatus.Size = New-Object System.Drawing.Size(700, 22)
$NovelStatus.ForeColor = [System.Drawing.Color]::SeaGreen
$NovelStatus.Text = '未导入'
$GN.Controls.Add($NovelStatus)

# ---------------- batch ----------------
$G2 = New-Object System.Windows.Forms.GroupBox
$G2.Text = '③ 批量生成视频（读取 shots.json，一个镜头一个镜头排队）'
$G2.Location = New-Object System.Drawing.Point(20, 370)
$G2.Size = New-Object System.Drawing.Size(930, 200)
$Form.Controls.Add($G2)

$TxtShots = New-Object System.Windows.Forms.TextBox
$TxtShots.Location = New-Object System.Drawing.Point(15, 30)
$TxtShots.Size = New-Object System.Drawing.Size(650, 28)
$TxtShots.Text = $ShotsDefault
$G2.Controls.Add($TxtShots)

$BtnPickShots = New-Object System.Windows.Forms.Button
$BtnPickShots.Text = '选择 shots.json…'
$BtnPickShots.Location = New-Object System.Drawing.Point(675, 28)
$BtnPickShots.Size = New-Object System.Drawing.Size(150, 32)
$G2.Controls.Add($BtnPickShots)

$BtnBatch = New-Object System.Windows.Forms.Button
$BtnBatch.Text = '开始批量生成'
$BtnBatch.Location = New-Object System.Drawing.Point(15, 68)
$BtnBatch.Size = New-Object System.Drawing.Size(170, 34)
$BtnBatch.BackColor = [System.Drawing.Color]::FromArgb(220, 245, 225)
$G2.Controls.Add($BtnBatch)

$BtnComfy = New-Object System.Windows.Forms.Button
$BtnComfy.Text = '启动 ComfyUI'
$BtnComfy.Location = New-Object System.Drawing.Point(200, 68)
$BtnComfy.Size = New-Object System.Drawing.Size(140, 34)
$G2.Controls.Add($BtnComfy)

$ChkOverwrite = New-Object System.Windows.Forms.CheckBox
$ChkOverwrite.Text = '覆盖已存在的镜头'
$ChkOverwrite.Location = New-Object System.Drawing.Point(350, 74)
$ChkOverwrite.Size = New-Object System.Drawing.Size(170, 24)
$G2.Controls.Add($ChkOverwrite)

$ChkChain = New-Object System.Windows.Forms.CheckBox
$ChkChain.Text = '跨镜接力（Motion Context）'
$ChkChain.Location = New-Object System.Drawing.Point(260, 118)
$ChkChain.Size = New-Object System.Drawing.Size(205, 24)
$G2.Controls.Add($ChkChain)
$ChkChain.Checked = $true

$ChkSla = New-Object System.Windows.Forms.CheckBox
$ChkSla.Text = 'SLA 稀疏加速（0.85）'
$ChkSla.Location = New-Object System.Drawing.Point(15, 154)
$ChkSla.Size = New-Object System.Drawing.Size(200, 24)
$G2.Controls.Add($ChkSla)
$ChkSla.Checked = $true

$ChkFa = New-Object System.Windows.Forms.CheckBox
$ChkFa.Text = 'RDNA3 Flash Attention'
$ChkFa.Location = New-Object System.Drawing.Point(225, 154)
$ChkFa.Size = New-Object System.Drawing.Size(210, 24)
$ChkFa.Checked = $true
$G2.Controls.Add($ChkFa)

$LblQual = New-Object System.Windows.Forms.Label
$LblQual.Text = '画幅/清晰度：'
$LblQual.Location = New-Object System.Drawing.Point(530, 74)
$LblQual.Size = New-Object System.Drawing.Size(90, 24)
$G2.Controls.Add($LblQual)

$CmbQual = New-Object System.Windows.Forms.ComboBox
$CmbQual.Location = New-Object System.Drawing.Point(625, 70)
$CmbQual.Size = New-Object System.Drawing.Size(270, 28)
$CmbQual.DropDownStyle = 'DropDownList'
[void]$CmbQual.Items.Add('横屏 768×512（最快）')
[void]$CmbQual.Items.Add('横屏 896×512')
[void]$CmbQual.Items.Add('横屏 1024×576（最清晰）')
[void]$CmbQual.Items.Add('竖屏 512×768（2:3，同像素）')
[void]$CmbQual.Items.Add('竖屏 576×1024（9:16 原生，+50%）')
$CmbQual.SelectedIndex = 0
$G2.Controls.Add($CmbQual)

$LblQualHint = New-Object System.Windows.Forms.Label
$LblQualHint.Text = '提示：改分辨率约重编译 1 分钟（历史 896 有过 20 分钟）；竖屏 576×1024 后期 2x 正好 1080×1920'
$LblQualHint.Location = New-Object System.Drawing.Point(15, 76)
$LblQualHint.Size = New-Object System.Drawing.Size(20, 20)
$LblQualHint.Visible = $false
$G2.Controls.Add($LblQualHint)

$BtnPause = New-Object System.Windows.Forms.Button
$BtnPause.Text = '暂停'
$BtnPause.Location = New-Object System.Drawing.Point(15, 112)
$BtnPause.Size = New-Object System.Drawing.Size(110, 34)
$BtnPause.Enabled = $false
$G2.Controls.Add($BtnPause)

$BtnAbort = New-Object System.Windows.Forms.Button
$BtnAbort.Text = '放弃任务'
$BtnAbort.Location = New-Object System.Drawing.Point(135, 112)
$BtnAbort.Size = New-Object System.Drawing.Size(110, 34)
$BtnAbort.Enabled = $false
$BtnAbort.BackColor = [System.Drawing.Color]::FromArgb(255, 225, 225)
$G2.Controls.Add($BtnAbort)

$PrgBar = New-Object System.Windows.Forms.ProgressBar
$PrgBar.Location = New-Object System.Drawing.Point(475, 118)
$PrgBar.Size = New-Object System.Drawing.Size(330, 22)
$PrgBar.Style = 'Continuous'
$G2.Controls.Add($PrgBar)

$LblProg = New-Object System.Windows.Forms.Label
$LblProg.Text = '进度：—'
$LblProg.Location = New-Object System.Drawing.Point(260, 118)
$LblProg.Size = New-Object System.Drawing.Size(210, 22)
$LblProg.ForeColor = [System.Drawing.Color]::DimGray
$G2.Controls.Add($LblProg)

# ---------------- assemble ----------------
$G3 = New-Object System.Windows.Forms.GroupBox
$G3.Text = '④ 拼接 + 字幕 + 自动配音'
$G3.Location = New-Object System.Drawing.Point(20, 580)
$G3.Size = New-Object System.Drawing.Size(930, 152)
$Form.Controls.Add($G3)

$BtnAssemble = New-Object System.Windows.Forms.Button
$BtnAssemble.Text = '拼接成片并生成字幕'
$BtnAssemble.Location = New-Object System.Drawing.Point(15, 28)
$BtnAssemble.Size = New-Object System.Drawing.Size(200, 36)
$BtnAssemble.BackColor = [System.Drawing.Color]::FromArgb(255, 240, 210)
$G3.Controls.Add($BtnAssemble)

$ChkBurn = New-Object System.Windows.Forms.CheckBox
$ChkBurn.Text = '把字幕烧进画面'
$ChkBurn.Location = New-Object System.Drawing.Point(235, 32)
$ChkBurn.Size = New-Object System.Drawing.Size(160, 24)
$G3.Controls.Add($ChkBurn)

$ChkTTS = New-Object System.Windows.Forms.CheckBox
$ChkTTS.Text = '自动TTS配音（含旁白）'
$ChkTTS.Location = New-Object System.Drawing.Point(400, 32)
$ChkTTS.Size = New-Object System.Drawing.Size(200, 24)
$ChkTTS.Checked = $true
$G3.Controls.Add($ChkTTS)

$BtnOpenOut = New-Object System.Windows.Forms.Button
$BtnOpenOut.Text = '打开输出目录'
$BtnOpenOut.Location = New-Object System.Drawing.Point(770, 26)
$BtnOpenOut.Size = New-Object System.Drawing.Size(140, 36)
$G3.Controls.Add($BtnOpenOut)

$LblVoice = New-Object System.Windows.Forms.Label
$LblVoice.Text = '台词音色：'
$LblVoice.Location = New-Object System.Drawing.Point(15, 70)
$LblVoice.Size = New-Object System.Drawing.Size(75, 24)
$G3.Controls.Add($LblVoice)

$CmbVoice = New-Object System.Windows.Forms.ComboBox
$CmbVoice.Location = New-Object System.Drawing.Point(90, 66)
$CmbVoice.Size = New-Object System.Drawing.Size(190, 28)
$CmbVoice.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbVoice)

$LblNarr = New-Object System.Windows.Forms.Label
$LblNarr.Text = '旁白音色：'
$LblNarr.Location = New-Object System.Drawing.Point(292, 70)
$LblNarr.Size = New-Object System.Drawing.Size(75, 24)
$G3.Controls.Add($LblNarr)

$CmbNarr = New-Object System.Windows.Forms.ComboBox
$CmbNarr.Location = New-Object System.Drawing.Point(367, 66)
$CmbNarr.Size = New-Object System.Drawing.Size(190, 28)
$CmbNarr.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbNarr)

$LblFemale = New-Object System.Windows.Forms.Label
$LblFemale.Text = '女主音色：'
$LblFemale.Location = New-Object System.Drawing.Point(570, 70)
$LblFemale.Size = New-Object System.Drawing.Size(75, 24)
$G3.Controls.Add($LblFemale)

$CmbFemale = New-Object System.Windows.Forms.ComboBox
$CmbFemale.Location = New-Object System.Drawing.Point(645, 66)
$CmbFemale.Size = New-Object System.Drawing.Size(190, 28)
$CmbFemale.DropDownStyle = 'DropDownList'
$G3.Controls.Add($CmbFemale)

$LblEngine = New-Object System.Windows.Forms.Label
$LblEngine.Text = '配音引擎：'
$LblEngine.Location = New-Object System.Drawing.Point(15, 104)
$LblEngine.Size = New-Object System.Drawing.Size(75, 24)
$G3.Controls.Add($LblEngine)

$CmbEngine = New-Object System.Windows.Forms.ComboBox
$CmbEngine.Location = New-Object System.Drawing.Point(90, 100)
$CmbEngine.Size = New-Object System.Drawing.Size(190, 28)
$CmbEngine.DropDownStyle = 'DropDownList'
[void]$CmbEngine.Items.Add('讯飞语音合成（推荐）')
[void]$CmbEngine.Items.Add('Edge-TTS（微软·免费）')
$G3.Controls.Add($CmbEngine)

$BtnPreview = New-Object System.Windows.Forms.Button
$BtnPreview.Text = '试听'
$BtnPreview.Location = New-Object System.Drawing.Point(292, 98)
$BtnPreview.Size = New-Object System.Drawing.Size(70, 30)
$G3.Controls.Add($BtnPreview)

$LblTtsHint = New-Object System.Windows.Forms.Label
$LblTtsHint.Text = '背景30% / 人声处自动闪避'
$LblTtsHint.Location = New-Object System.Drawing.Point(375, 104)
$LblTtsHint.Size = New-Object System.Drawing.Size(220, 24)
$LblTtsHint.ForeColor = [System.Drawing.Color]::DimGray
$G3.Controls.Add($LblTtsHint)

$BtnFaceCheck = New-Object System.Windows.Forms.Button
$BtnFaceCheck.Text = '人脸体检'
$BtnFaceCheck.Location = New-Object System.Drawing.Point(610, 98)
$BtnFaceCheck.Size = New-Object System.Drawing.Size(150, 30)
$G3.Controls.Add($BtnFaceCheck)

$BtnGuardLog = New-Object System.Windows.Forms.Button
$BtnGuardLog.Text = '温控日志'
$BtnGuardLog.Location = New-Object System.Drawing.Point(610, 26)
$BtnGuardLog.Size = New-Object System.Drawing.Size(150, 36)
$G3.Controls.Add($BtnGuardLog)

# ---------------- log ----------------
$LogBox = New-Object System.Windows.Forms.TextBox
$LogBox.Location = New-Object System.Drawing.Point(20, 742)
$LogBox.Size = New-Object System.Drawing.Size(930, 128)
$LogBox.Multiline = $true
$LogBox.ScrollBars = 'Vertical'
$LogBox.ReadOnly = $true
$LogBox.BackColor = [System.Drawing.Color]::White
$LogBox.Font = New-Object System.Drawing.Font('Consolas', 9)
$Form.Controls.Add($LogBox)

$Status = New-Object System.Windows.Forms.Label
$Status.Text = '就绪'
$Status.Location = New-Object System.Drawing.Point(20, 878)
$Status.Size = New-Object System.Drawing.Size(430, 24)
$Status.ForeColor = [System.Drawing.Color]::DimGray
$Form.Controls.Add($Status)

$LblTemps = New-Object System.Windows.Forms.Label
$LblTemps.Text = '温控：读取中…'
$LblTemps.Location = New-Object System.Drawing.Point(455, 878)
$LblTemps.Size = New-Object System.Drawing.Size(495, 24)
$LblTemps.TextAlign = 'MiddleRight'
$LblTemps.ForeColor = [System.Drawing.Color]::DimGray
$Form.Controls.Add($LblTemps)

function Add-Log([string]$s) {
    $LogBox.AppendText($s + "`r`n")
    $LogBox.SelectionStart = $LogBox.TextLength
    $LogBox.ScrollToCaret()
    [System.Windows.Forms.Application]::DoEvents()
}

function Set-Busy([bool]$busy) {
    foreach ($b in @($BtnImport, $BtnGenRef, $BtnPickNovel, $BtnNovel2Json, $BtnPickShots, $BtnBatch, $BtnComfy, $BtnAssemble, $BtnOpenOut)) {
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
        if ($chunk -match 'GPU过热暂停解除') {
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
            $LblProg.Text = "已生成 $n / $($script:BatchTotal)"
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
    if (-not (Test-Path $bat)) { $bat = 'G:\ComfyUI\ai\AutoLaunch_ComfyUI.bat' }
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
    [System.Windows.Forms.MessageBox]::Show('ComfyUI 启动超时。' + "`n`n" + '点任务栏里最小化的 ComfyUI_Engine 窗口能看到具体报错；' + "`n" + '也可以双击 G:\ComfyUI\ai\AutoLaunch_ComfyUI.bat 手动跑一次。')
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
                Copy-Item $dlg.FileNames[$i] ("G:\ComfyUI\ai\ComfyUI\input\novel_ref_" + $tag + ".png") -Force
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
    Start-Py @('text_to_json.py', '--input', $novel, '--out', $dst) '小说转JSON'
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
if ($ChkChain.Checked) { $a += @('--chain', '--chain-context', '22') }
    if ($ChkSla.Checked) { $a += @('--sla', '0.85') }
    if ($ChkFa.Checked) { $a += @('--rdna3fa') }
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
        [System.Windows.Forms.MessageBox]::Show('ComfyUI 在 100 秒内没起来。' + "`n`n" + '点任务栏里最小化的 ComfyUI_Engine 窗口看报错；' + "`n" + '或双击 G:\ComfyUI\ai\AutoLaunch_ComfyUI.bat 手动运行。')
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

$script:Timer.Start()
Init-TtsUi
Ensure-Guard
[void]$Form.ShowDialog()
