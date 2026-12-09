<#
  启动 TRC v4.4 单节点（devnode/server_v4.py）。

  用法：
    powershell -ExecutionPolicy Bypass -File devnode\run_v4.ps1
    powershell -ExecutionPolicy Bypass -File devnode\run_v4.ps1 -Port 8791
    powershell -ExecutionPolicy Bypass -File devnode\run_v4.ps1 -Python C:\Python312\python.exe

  为什么需要这个脚本：Windows 上 PATH 里的 python 常是 Microsoft Store 的占位符，
  跑起来直接返回 9009（Python was not found）。脚本会逐个试候选解释器，只接受真正
  能跑 Python 3 的那个，再启动节点。
#>
param(
  [int]$Port = 8790,
  [string]$DataDir = "",
  [string]$Python = "",
  [switch]$NoAutoMine
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-Python([string]$path) {
  if (-not $path -or -not (Test-Path -LiteralPath $path)) { return $false }
  $out = & $path -c "import sys; print(sys.version_info[0])" 2>$null
  return ($LASTEXITCODE -eq 0 -and "$out".Trim() -eq "3")
}

$candidates = @()
if ($Python) { $candidates += $Python }
if ($env:TRC_PYTHON) { $candidates += $env:TRC_PYTHON }

foreach ($name in @("python", "python3", "py")) {
  $cmd = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd -and $cmd.Source -and $cmd.Source -notmatch "WindowsApps") { $candidates += $cmd.Source }
}

$candidates += @(
  (Join-Path $here "..\.venv\Scripts\python.exe"),
  (Join-Path $here "..\..\ai-model\.venv\Scripts\python.exe"),
  (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
  (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
  (Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"),
  "C:\Python312\python.exe",
  "C:\Python311\python.exe"
)

$py = $null
foreach ($c in $candidates) {
  if (Test-Python $c) { $py = $c; break }
}

if (-not $py) {
  Write-Host "找不到可用的 Python 3。请显式指定：run_v4.ps1 -Python <python.exe 全路径>" -ForegroundColor Red
  Write-Host "已试过：" -ForegroundColor DarkGray
  $candidates | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkGray }
  exit 1
}

$argList = @((Join-Path $here "server_v4.py"), "--port", "$Port")
if ($DataDir) { $argList += @("--data-dir", $DataDir) }
if ($NoAutoMine) { $argList += "--no-auto-mine" }

Write-Host "使用解释器：$py" -ForegroundColor DarkGray
Write-Host "RPC：http://127.0.0.1:$Port/rpc    前端：cd uniapp-trc && pnpm dev:h5（9110）" -ForegroundColor DarkGray
& $py @argList
