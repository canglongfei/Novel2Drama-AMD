@echo off
echo ==================================================
echo    Novel2Drama-AMD 专属流水线 (优化: 弑神者十香)
echo ==================================================
cd /d "%~dp0"
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8188/system_stats -TimeoutSec 2 ^| Out-Null; exit 0 } catch { exit 1 }"
if not errorlevel 1 (
  start "" http://127.0.0.1:8188
  exit /b 0
)
start "" /min "..\AutoLaunch_ComfyUI.bat"
echo Starting ComfyUI...
for /l %%i in (1,1,90) do (
  timeout /t 2 /nobreak >nul
  powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8188/system_stats -TimeoutSec 2 ^| Out-Null; exit 0 } catch { exit 1 }"
  if not errorlevel 1 goto ready
)
echo Timeout. Please start ComfyUI manually.
pause
exit /b 1
:ready
start "" http://127.0.0.1:8188
