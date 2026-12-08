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

$args = @(
  "--noconsole",
  "-y",
  "--name", "抽選ツール",
  "--collect-submodules", "core",
  "--collect-submodules", "launcher_core",
  "--collect-submodules", "selenium",
  "--collect-submodules", "bs4",
  "--collect-submodules", "googleapiclient",
  "--collect-submodules", "google.oauth2",
  "--collect-submodules", "webview",
  "--distpath", "artifacts/dist",
  "--workpath", "artifacts/build",
  "--add-data", "app/launcher_ui.html;.",
  "--add-data", "app/tool_registry.py;.",
  "--add-data", "app/version.py;."
)

Get-ChildItem app/launcher_web -File | Sort-Object Name | ForEach-Object {
  $args += @("--add-data", "app/launcher_web/$($_.Name);launcher_web")
}
Get-ChildItem app/core -Filter *.py | Sort-Object Name | ForEach-Object {
  $args += @("--add-data", "app/core/$($_.Name);core")
}
Get-ChildItem app/tools -Filter *.py | Sort-Object Name | ForEach-Object {
  $args += @("--add-data", "app/tools/$($_.Name);tools")
}

$args += "app/launcher.py"

& $PyCmd @PyBaseArgs -m PyInstaller @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Build complete. Output: artifacts\dist\抽選ツール\抽選ツール.exe"
