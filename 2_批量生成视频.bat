@echo off
echo ==================================================
echo    Novel2Drama-AMD 专属流水线 (优化: 弑神者十香)
echo ==================================================
cd /d "%~dp0"
set "PY=..\python_embeded\python.exe"
if not exist "%PY%" set "PY=G:\ComfyUI\ai\python_embeded\python.exe"
set "SHOTS=%~1"
if "%SHOTS%"=="" set "SHOTS=shots.json"
if not exist "%SHOTS%" (
  echo Missing %SHOTS%
  pause
  exit /b 1
)
echo Batch video generation: %SHOTS%
"%PY%" run_batch.py --shots "%SHOTS%" %2 %3 %4 %5
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" start "" explorer "G:\ComfyUI\ai\ComfyUI\output\novel"
pause
exit /b %RC%
