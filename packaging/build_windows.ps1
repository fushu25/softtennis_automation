$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Resolve-Path (Join-Path $ScriptDir "..")
Set-Location $RootDir

if (Get-Command python -ErrorAction SilentlyContinue) {
  $PyCmd = "python"
  $PyBaseArgs = @()
} else {
  $PyCmd = "py"
  $PyBaseArgs = @("-3")
}

& $PyCmd @PyBaseArgs -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $PyCmd @PyBaseArgs -m pip install pyinstaller pywebview selenium beautifulsoup4 google-api-python-client google-auth
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$SpecFile = (Get-ChildItem -Path "packaging" -Filter "*.spec" | Select-Object -First 1).FullName
if (-not $SpecFile) {
  throw "PyInstaller spec file not found under packaging/"
}

& $PyCmd @PyBaseArgs -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build $SpecFile
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Build complete under artifacts/dist/"
