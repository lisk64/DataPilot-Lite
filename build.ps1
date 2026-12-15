param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Project virtual environment not found. Create .venv and install dependencies first."
}

Push-Location $ProjectRoot
try {
    & $Python -m PyInstaller --version | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller is missing. Install requirements-build.txt first."
    }

    $Arguments = @("--noconfirm", "datapilot.spec")
    if ($Clean) {
        $Arguments = @("--clean") + $Arguments
    }

    & $Python -m PyInstaller @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed with exit code $LASTEXITCODE"
    }

    $Output = Join-Path $ProjectRoot "dist\DataPilot Lite.exe"
    if (-not (Test-Path -LiteralPath $Output)) {
        throw "Build finished without the expected output: $Output"
    }

    $File = Get-Item -LiteralPath $Output
    $Hash = Get-FileHash -LiteralPath $Output -Algorithm SHA256
    Write-Host "Build complete: $($File.FullName)"
    Write-Host "File size: $([math]::Round($File.Length / 1MB, 2)) MB"
    Write-Host "SHA256: $($Hash.Hash)"
}
finally {
    Pop-Location
}
