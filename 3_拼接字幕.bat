@echo off
cd /d "%~dp0"
set "PY=..\python_embeded\python.exe"
if not exist "%PY%" set "PY=%~dp0..\python_embeded\python.exe"
set "SHOTS=%~1"
if "%SHOTS%"=="" set "SHOTS=shots.json"
if not exist "%SHOTS%" (
  echo Missing %SHOTS%
  pause
  exit /b 1
)
echo Assembling: %SHOTS%
"%PY%" assemble.py --shots "%SHOTS%" %2 %3
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" start "" explorer "%~dp0..\ComfyUI\output\novel"
pause
exit /b %RC%
