$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = $env:PYTHON
if (-not $Python) {
    $Python = "python"
}

& $Python -m pip install -r requirements.txt -r requirements-build.txt
if ($env:WRITECOULD_SKIP_TESTS -ne "1") {
    & $Python -m unittest discover -s ai_photography/tests -t . -v
    if ($LASTEXITCODE -ne 0) {
        throw "Test suite failed."
    }
}

$Dist = Join-Path $Root "dist"
$StudioDir = Join-Path $Dist "WriteCould-Studio"
$PackRoot = Join-Path $Dist "WriteCould-Studio-Windows"

if (Test-Path $Dist) {
    Remove-Item -Recurse -Force $Dist
}

& $Python -m PyInstaller --noconfirm --clean (Join-Path $Root "packaging\writecould_studio.spec")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

if (Test-Path $PackRoot) {
    Remove-Item -Recurse -Force $PackRoot
}
New-Item -ItemType Directory -Path $PackRoot | Out-Null
Copy-Item -Recurse -Force $StudioDir\* $PackRoot
Copy-Item -Force (Join-Path $Root "LICENSE") (Join-Path $PackRoot "LICENSE")
Copy-Item -Force (Join-Path $Root "docs\studio-quickstart-zh.md") (Join-Path $PackRoot "studio-quickstart-zh.md")
Copy-Item -Force (Join-Path $Root "docs\studio-quickstart-en.md") (Join-Path $PackRoot "studio-quickstart-en.md")
Copy-Item -Force (Join-Path $Root "packaging\Start-WriteCould-Studio.bat") (Join-Path $PackRoot "Start-WriteCould-Studio.bat")

$StudioZip = Join-Path $Dist "WriteCould-Studio-Windows.zip"
if (Test-Path $StudioZip) { Remove-Item -Force $StudioZip }
Compress-Archive -Path $PackRoot -DestinationPath $StudioZip

$Exe = Join-Path $PackRoot "WriteCould-Studio.exe"
& $Exe --smoke-test --no-browser --port 0 --dataset-dir (Join-Path $PackRoot "_smoke_training") --store (Join-Path $PackRoot "_smoke_store") --export-dir (Join-Path $PackRoot "_smoke_exports")
if ($LASTEXITCODE -ne 0) {
    throw "Packaged Studio smoke test failed."
}

Write-Host "Built $StudioZip"
