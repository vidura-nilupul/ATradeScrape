Write-Warning "The legacy embedded-runtime packager is retired. Use scripts\build_windows.ps1 instead."
$Builder = Join-Path $PSScriptRoot "build_windows.ps1"
if (-not (Test-Path $Builder)) { throw "Windows build script not found: $Builder" }
& $Builder -Clean
exit $LASTEXITCODE
