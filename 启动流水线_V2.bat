@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 启动流水线 V2.0.0
cd /d "%~dp0"
set "LMSTUDIO=C:\Program Files\LM Studio\LM Studio.exe"

rem ==================================================================
rem  启动流水线 V2.0.0
rem  B站  : 弑神者十香
rem  GitHub: canglongfei
rem  仅负责启动与环境检查，不修改任何现有程序或脚本。
rem ==================================================================

echo.
echo  ################################################################
echo  #                    启动流水线  V2.0.0                     #
echo  #  作者      : 弑神者十香（B站）                             #
echo  #  GitHub     : canglongfei                                 #
echo  #  版本      : V2.0.0                                       #
echo  #  一键入口  : 打开图形界面（推荐）                         #
echo  ################################################################
echo.
echo  [检查] 正在检测运行环境，请稍候...
echo.

if exist "%~dp0..\python_embeded\python.exe" (
    echo  [ OK ] 嵌入式 Python  已就绪    %~dp0..\python_embeded\python.exe
) else (
    echo  [XX] 嵌入式 Python  未找到    %~dp0..\python_embeded\python.exe
)
echo.

if exist "%~dp0pipeline_gui.ps1" (
    echo  [ OK ] 图形界面脚本  已就绪    %~dp0pipeline_gui.ps1
) else (
    echo  [XX] 图形界面脚本  未找到    %~dp0pipeline_gui.ps1
)
echo.

call :probe 8188
if errorlevel 1 (
    echo  [XX] ComfyUI        离线     http://127.0.0.1:8188
) else (
    echo  [ OK ] ComfyUI        在线     http://127.0.0.1:8188
)
echo.

call :probe 1234
if errorlevel 1 (
    echo  [提示] LM Studio     离线     http://127.0.0.1:1234
) else (
    echo  [提示] LM Studio     在线     http://127.0.0.1:1234
)
echo.

call :probe 11434
if errorlevel 1 (
    echo  [提示] Ollama        离线     http://127.0.0.1:11434
) else (
    echo  [提示] Ollama        在线     http://127.0.0.1:11434
)
echo.

:menu
echo  ------------------------------------------------------------------
echo  [菜单] 请选择要执行的操作：
echo.
echo    [1] 打开图形界面（推荐）
echo    [2] 启动 ComfyUI
echo    [3] 启动 LM Studio
echo    [4] 启动 Ollama（ollama serve）
echo    [5] 打开输出目录
echo    [0] 退出
echo.
set "choice="
set /p choice=请输入编号后回车: 
echo.

if "%choice%"=="1" goto opt_gui
if "%choice%"=="2" goto opt_comfy
if "%choice%"=="3" goto opt_lm
if "%choice%"=="4" goto opt_ollama
if "%choice%"=="5" goto opt_output
if "%choice%"=="0" goto end
echo  [提示] 输入无效，请输入 0-5 之间的编号。
echo.
goto menu

:opt_gui
if exist "%~dp0pipeline_gui.ps1" (
    echo  [启动] 正在打开图形界面...
    start "" powershell.exe -STA -ExecutionPolicy Bypass -File "%~dp0pipeline_gui.ps1"
    echo  [完成] 图形界面已启动。
) else (
    echo  [错误] 未找到 pipeline_gui.ps1，请检查文件是否完整。
)
echo.
goto menu

:opt_comfy
if exist "%~dp00_启动ComfyUI.bat" (
    echo  [启动] 正在调用 0_启动ComfyUI.bat...
    start /min "" "%~dp00_启动ComfyUI.bat"
    echo  [完成] ComfyUI 启动流程已触发。
) else (
    echo  [错误] 未找到 0_启动ComfyUI.bat，无法启动 ComfyUI。
)
echo.
goto menu

:opt_lm
if exist "%LMSTUDIO%" (
    echo  [启动] 正在启动 LM Studio...
    start "" "%LMSTUDIO%"
    echo  [完成] LM Studio 已启动。
) else (
    echo  [警告] 未找到 LM Studio：%LMSTUDIO%，请改脚本顶部的 LMSTUDIO 变量。
)
echo.
goto menu

:opt_ollama
where ollama >nul 2>&1
if not errorlevel 1 (
    echo  [启动] 正在启动 Ollama 服务...
    start "" /min ollama serve
    echo  [完成] Ollama 服务已启动。
) else (
    echo  [警告] 未检测到 ollama，请先安装后重试：https://ollama.com
)
echo.
goto menu

:opt_output
if exist "%~dp0..\ComfyUI\output\novel" (
    start "" explorer.exe "%~dp0..\ComfyUI\output\novel"
    echo  [完成] 已打开输出目录。
) else (
    echo  [警告] 输出目录尚不存在，仍尝试打开...
    start "" explorer.exe "%~dp0..\ComfyUI\output\novel"
    echo  [完成] 已尝试打开输出目录。
)
echo.
goto menu

:end
echo.
echo  ################################################################
echo  #                  启动流水线  V2.0.0  再见                  #
echo  ################################################################
endlocal
exit /b 0

:probe
set "P=%~1"
powershell -NoProfile -Command "$c=New-Object System.Net.Sockets.TcpClient; try { $ar=$c.BeginConnect('127.0.0.1',%P%,$null,$null); if($ar.AsyncWaitHandle.WaitOne(400)) { try { $null=$c.EndConnect($ar); $c.Close(); exit 0 } catch { try{$c.Close()}catch{}; exit 1 } } } catch { exit 1 }; try{$c.Close()}catch{}; exit 1" < nul
set "RC=%ERRORLEVEL%"
exit /b %RC%
