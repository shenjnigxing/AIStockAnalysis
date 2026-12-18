<#
.SYNOPSIS
  Start the stock assistant API using the repository virtual environment.

.DESCRIPTION
  This script exists because the obvious command silently breaks on Windows:

    uvicorn app.main:app --reload

  The uvicorn reloader spawns its worker through the multiprocessing spawn
  context, which on Windows uses sys._base_executable.  Inside a virtual
  environment that is the base interpreter, so the worker loses the
  environment site-packages and reports "AkShare is not installed" even
  though it is installed.

  This script picks the repository interpreter, puts every source root on
  PYTHONPATH, runs a dependency preflight, and then starts the in-process
  reloader (apps/api/dev_server.py) which never spawns a second interpreter.

.PARAMETER Port
  TCP port for the API. Defaults to 8000.

.PARAMETER BindAddress
  Bind address. Defaults to 127.0.0.1.

.PARAMETER Mock
  Use the deterministic mock market data provider instead of AkShare.

.PARAMETER NoReload
  Disable source watching and serve until interrupted.

.EXAMPLE
  pwsh -File infra/scripts/start_api.ps1

  pwsh -File infra/scripts/start_api.ps1 -Port 8010 -Mock
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$BindAddress = "127.0.0.1",
    [switch]$Mock,
    [switch]$NoReload
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = (Resolve-Path (Join-Path $scriptDir "..\..")).Path
$apiDir = Join-Path $repoRoot "apps\api"

# ------------------------------------------------------------------
# 1. pick the interpreter
# ------------------------------------------------------------------
$candidates = @(
    (Join-Path $repoRoot "apps\api\.venv311\Scripts\python.exe"),
    (Join-Path $repoRoot "apps\api\.venv\Scripts\python.exe")
)
$python = $null
foreach ($candidate in $candidates) {
    if (Test-Path $candidate) {
        $python = $candidate
        break
    }
}
if (-not $python) {
    Write-Error "未找到仓库内的虚拟环境，请先执行：pwsh -File infra/scripts/dev_bootstrap.ps1"
    exit 1
}

Write-Host "使用解释器: $python" -ForegroundColor Cyan

# ------------------------------------------------------------------
# 2. make every source root importable without installing the package
# ------------------------------------------------------------------
$pythonPaths = New-Object System.Collections.Generic.List[string]
$pythonPaths.Add($apiDir)
Get-ChildItem -Path (Join-Path $repoRoot "packages") -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $pythonPaths.Add($_.FullName)
}
Get-ChildItem -Path (Join-Path $repoRoot "services") -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $pythonPaths.Add($_.FullName)
}
$env:PYTHONPATH = ($pythonPaths -join [IO.Path]::PathSeparator)

# ------------------------------------------------------------------
# 3. preflight
# ------------------------------------------------------------------
& $python -c "import sys; print(sys.executable)"
if ($LASTEXITCODE -ne 0) {
    Write-Error "解释器无法执行：$python"
    exit 1
}

if ($Mock) {
    $env:MARKET_DATA_PROVIDER = "mock"
    Write-Host "行情数据源: mock（确定性演示数据）" -ForegroundColor Yellow
} else {
    & $python -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('akshare') else 1)"
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "当前解释器无法导入 akshare；真实行情同步会失败。请执行：pwsh -File infra/scripts/dev_bootstrap.ps1"
    } else {
        Write-Host "行情数据源: akshare（真实数据可用）" -ForegroundColor Green
    }
}

$env:API_HOST = $BindAddress
$env:API_PORT = "$Port"
if ($NoReload) {
    $env:API_DEV_RELOAD = "0"
}

Push-Location $apiDir
try {
    & $python (Join-Path $apiDir "dev_server.py")
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
