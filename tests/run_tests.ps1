# 开源基线自检入口（Windows PowerShell 5.1）
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONDONTWRITEBYTECODE = '1'

$Py = $env:PYTHON
if (-not $Py -or -not (Test-Path $Py)) { $Py = (Join-Path $Root '..\python_embeded\python.exe') }
if (-not (Test-Path $Py)) { $Py = 'python' }

Write-Host "== 测试根目录: $Root" -ForegroundColor Cyan
Write-Host "== Python: $Py" -ForegroundColor Cyan
& $Py -m unittest discover -s tests -v
exit $LASTEXITCODE
