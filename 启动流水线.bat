@echo off
echo ==================================================
echo    Novel2Drama-AMD 专属流水线 (优化: 弑神者十香)
echo ==================================================
cd /d "%~dp0"
rem 温控守护随流水线一起拉起（计划任务本身也是登录自启，这里再兜一层）
schtasks /Query /TN H3TempGuard >nul 2>&1
if not errorlevel 1 schtasks /Run /TN H3TempGuard >nul 2>&1
start "" powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0pipeline_gui.ps1"