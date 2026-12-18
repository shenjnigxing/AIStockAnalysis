param(
  [switch]$RunTests,
  [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")

Write-Host "[bootstrap] installing the backend distribution"
& $Python -m pip install -e "$RepoRoot[dev]"

Write-Host "[bootstrap] installing web dependencies"
Push-Location (Join-Path $RepoRoot "apps\web")
try {
  npm install
}
finally {
  Pop-Location
}

if ($RunTests) {
  Write-Host "[bootstrap] running the backend test suite"
  Push-Location $RepoRoot
  try {
    & $Python -m pytest -q
  }
  finally {
    Pop-Location
  }
}

Write-Host "[bootstrap] done"
