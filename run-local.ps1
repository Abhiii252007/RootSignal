param(
    [switch]$InstallModel,
    [switch]$Analyze,
    [switch]$Update
)

$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program exited with code $LASTEXITCODE."
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $venvPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    $ready = Join-Path $PSScriptRoot '.venv/.rootsignal-ready'
    $firstRun = -not (Test-Path -LiteralPath $ready)
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Invoke-Checked 'python' @('-m', 'venv', '.venv')
    }
    if ($firstRun -or $Update -or $InstallModel) {
        $requirements = if ($InstallModel) { 'requirements-ml.txt' } else { 'requirements.txt' }
        Invoke-Checked $venvPython @('-m', 'pip', 'install', '-r', $requirements)
    }
    if ($InstallModel) {
        Invoke-Checked $venvPython @('-m', 'backend.app', 'model')
    }
    if ($Update -or -not (Test-Path -LiteralPath 'frontend/dist/index.html')) {
        Invoke-Checked 'npm.cmd' @('--prefix', 'frontend', 'ci')
        Invoke-Checked 'npm.cmd' @('--prefix', 'frontend', 'run', 'build')
    }
    Invoke-Checked $venvPython @('-m', 'backend.app', 'migrate')
    Invoke-Checked $venvPython @('-m', 'backend.app', 'seed')
    if ($firstRun -or $Analyze -or $InstallModel) {
        Invoke-Checked $venvPython @('-m', 'backend.app', 'analyze')
    }
    Set-Content -LiteralPath $ready -Value 'ready'
    Invoke-Checked $venvPython @('-m', 'backend.app', 'serve')
}
finally {
    Pop-Location
}
