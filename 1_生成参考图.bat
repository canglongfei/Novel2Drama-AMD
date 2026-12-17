@echo off
cd /d "%~dp0"
if "%~1"=="" goto gui
echo Importing photo: %~1
copy /y "%~1" "%~dp0refs\hero.png" >nul
if errorlevel 1 goto fail
copy /y "%~1" "%~dp0..\ComfyUI\input\novel_ref_hero.png" >nul
echo Saved to refs\hero.png
pause
exit /b 0
:gui
start "" powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0pipeline_gui.ps1"
exit /b 0
:fail
echo Copy failed.
pause
exit /b 1
