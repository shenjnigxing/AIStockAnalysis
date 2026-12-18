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

.PARAMETER Python
  Explicit Python executable. Otherwise .venv and .venv311 are checked,
  preferring an environment where AkShare can be imported.

.EXAMPLE
  powershell -File infra/scripts/start_api.ps1

  powershell -File infra/scripts/start_api.ps1 -Port 8010 -Mock
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$BindAddress = "127.0.0.1",
    [switch]$Mock,
    [switch]$NoReload,
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = (Resolve-Path (Join-Path $scriptDir "..\..")).Path
$apiDir = Join-Path $repoRoot "apps\api"

# ------------------------------------------------------------------
# 1. pick the interpreter
# ------------------------------------------------------------------
$candidates = @()
if ($Python) {
    if (-not (Test-Path $Python)) {
        Write-Error "指定的 Python 不存在：$Python"
        exit 1
    }
    $candidates = @((Resolve-Path $Python).Path)
} else {
    # The current Windows workflow uses .venv; .venv311 remains supported.
    $candidates = @(
        (Join-Path $repoRoot "apps\api\.venv\Scripts\python.exe"),
        (Join-Path $repoRoot "apps\api\.venv311\Scripts\python.exe")
    ) | Where-Object { Test-Path $_ }
}

$python = $null
$fallbackPython = $null
foreach ($candidate in $candidates) {
    if (-not (Test-Path $candidate)) { continue }
    if (-not $fallbackPython) { $fallbackPython = $candidate }
    if ($Mock) {
        $python = $candidate
        break
    }
    $importCheck = & $candidate -c "import akshare; print('AkShare', getattr(akshare, '__version__', 'version unknown'))" 2>&1
    if ($LASTEXITCODE -eq 0) {
        $python = $candidate
        $akshareImportReport = ($importCheck -join "`n")
        break
    } else {
        Write-Host "AkShare 导入失败: $candidate" -ForegroundColor Yellow
        Write-Host ($importCheck -join "`n") -ForegroundColor DarkYellow
    }
}
if (-not $python -and $Mock) { $python = $fallbackPython }
if (-not $python) {
    if (-not $fallbackPython) {
        Write-Error "未找到仓库内的虚拟环境，请先执行：powershell -File infra/scripts/dev_bootstrap.ps1"
    } else {
        Write-Error "找到 Python 虚拟环境，但 AkShare 无法成功导入。请在目标环境安装依赖：`n& `"$fallbackPython`" -m pip install -r `"$apiDir\requirements.txt`"`n安装完成后重新运行本脚本。"
    }
    exit 1
}

Write-Host "使用解释器: $python" -ForegroundColor Cyan
& $python -c "import sys; print('Python版本:', sys.version.split()[0]); print('解释器:', sys.executable)"
if ($LASTEXITCODE -ne 0) { Write-Error "解释器无法执行：$python"; exit 1 }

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
if ($Mock) {
    $env:MARKET_DATA_PROVIDER = "mock"
    Write-Host "行情数据源: mock（确定性演示数据）" -ForegroundColor Yellow
} else {
    & $python -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('akshare') else 1)"
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "当前选中的解释器无法导入 akshare；真实行情同步会失败。请安装依赖，或通过 -Python 指定已安装 AkShare 的解释器。"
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
