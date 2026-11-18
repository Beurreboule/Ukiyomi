# Construit Ukiyomi.exe (dossier dist\app\Ukiyomi) puis la version portable dist\Ukiyomi-<version>-portable.zip.
#
#     powershell -ExecutionPolicy Bypass -File packaging\build.ps1
#
# Prérequis : l'environnement .venv avec PyInstaller (pip install -e ".[build]").
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"

& $python -m PyInstaller packaging\ukiyomi.spec --noconfirm --log-level WARN --distpath dist\app
if ($LASTEXITCODE -ne 0) { throw "échec de PyInstaller" }

$version = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
$zip = Join-Path $root "dist\Ukiyomi-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $root "dist\app\Ukiyomi") -DestinationPath $zip
Write-Host "Construit : dist\app\Ukiyomi\Ukiyomi.exe et $zip"

# Installateur (si Inno Setup 6 est installé : winget install JRSoftware.InnoSetup)
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc /Q "/DAppVersion=$version" packaging\ukiyomi.iss
    if ($LASTEXITCODE -ne 0) { throw "échec d'Inno Setup" }
    Write-Host "Construit : dist\Ukiyomi-$version-setup.exe"
} else {
    Write-Host "Inno Setup absent : pas d'installateur (seulement le dossier et le zip)."
}
