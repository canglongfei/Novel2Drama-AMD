# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
# 批处理进程控制：暂停 / 继续 / 放弃（GUI 之外的命令行备用手段）
#
# 用法（在 pipeline 目录）：
#   powershell -STA -ExecutionPolicy Bypass -File proc_ctl.ps1 -Action pause
#   powershell -STA -ExecutionPolicy Bypass -File proc_ctl.ps1 -Action resume
#   powershell -STA -ExecutionPolicy Bypass -File proc_ctl.ps1 -Action status
#   powershell -STA -ExecutionPolicy Bypass -File proc_ctl.ps1 -Action abort
param(
    [ValidateSet('pause', 'resume', 'status', 'abort')]
    [string]$Action = 'status',
    [int]$ComfyPort = 8188
)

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

function Get-BatchProcs {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -match 'run_batch\.py' }
}

$procs = @(Get-BatchProcs)
if ($procs.Count -eq 0) {
    '没有找到正在运行的 run_batch.py 进程。'
    exit 0
}

foreach ($p in $procs) {
    $procId = [int]$p.ProcessId
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    $cpu0 = if ($proc) { $proc.TotalProcessorTime.TotalSeconds } else { 0 }

    switch ($Action) {
        'status' {
            if ($proc) {
                Start-Sleep -Milliseconds 600
                $proc.Refresh()
                $cpu1 = $proc.TotalProcessorTime.TotalSeconds
                $state = if ([math]::Abs($cpu1 - $cpu0) -lt 0.001) { '已暂停(挂起)' } else { '运行中' }
                "PID=$procId  $state  CPU=$([math]::Round($cpu1,2))s"
            }
        }
        'pause' {
            $h = [NativeProc]::OpenProcess(0x0800, $false, $procId)
            if ($h -eq [IntPtr]::Zero) { "PID=$procId 打开失败（需要管理员权限）"; continue }
            $rc = [NativeProc]::NtSuspendProcess($h); [NativeProc]::CloseHandle($h) | Out-Null
            if ($rc -eq 0) { "PID=$procId 已暂停（当前镜头会跑完，之后不再开新镜头）" } else { "PID=$procId 暂停失败 rc=$rc" }
        }
        'resume' {
            $h = [NativeProc]::OpenProcess(0x0800, $false, $procId)
            if ($h -eq [IntPtr]::Zero) { "PID=$procId 打开失败（需要管理员权限）"; continue }
            $rc = [NativeProc]::NtResumeProcess($h); [NativeProc]::CloseHandle($h) | Out-Null
            if ($rc -eq 0) { "PID=$procId 已继续" } else { "PID=$procId 恢复失败 rc=$rc" }
        }
        'abort' {
            # 先恢复（挂起的进程也允许杀，但保险起见）
            $h = [NativeProc]::OpenProcess(0x0800, $false, $procId)
            if ($h -ne [IntPtr]::Zero) { [void][NativeProc]::NtResumeProcess($h); [NativeProc]::CloseHandle($h) | Out-Null }
            try {
                Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$ComfyPort/interrupt" -Method POST `
                    -Body '{}' -ContentType 'application/json' -TimeoutSec 5 | Out-Null
                '已通知 ComfyUI 中断当前镜头'
            } catch { 'ComfyUI 中断请求失败（可能本来就空闲）' }
            try { Stop-Process -Id $procId -Force; "PID=$procId 已终止" } catch { "PID=$procId 终止失败" }
        }
    }
}