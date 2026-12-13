# Builds the standalone Windows app: dist\ExpSoftware.exe (one file, no Python needed),
# plus the files a release publishes:
#   dist\ExpSoftware-windows-x64.exe          a copy under the release's name
#   dist\ExpSoftware-windows-x64.exe.sha256   its checksum (the app's updater checks it)
#   dist\StudentOrganizer-windows-x64.exe(.sha256)   the same bytes under the app's old name: copies
#                                              0.2.2 and 0.3.0 only look for that name
# Then (unless -NoShortcuts) refreshes the Start Menu/Desktop shortcuts to point at it.
# The build tool goes into a private .venv-build folder here, at the versions pinned in
# requirements-build.txt. The app is not signed (that costs money): Windows SmartScreen may say
# "unknown publisher" the first time (More info > Run anyway).
# Optional: the app also runs fine straight from source via "ExpSoftware.pyw".
#
# Run:  powershell -ExecutionPolicy Bypass -File build_exe.ps1

param([switch]$NoShortcuts)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$release = "ExpSoftware-windows-x64.exe"
$legacy = "StudentOrganizer-windows-x64.exe"

if (-not (Test-Path ".venv-build\Scripts\python.exe")) { python -m venv .venv-build }
$py = Join-Path $root ".venv-build\Scripts\python.exe"
& $py -m pip install --quiet -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Installing the build tools failed." }
if (-not (Test-Path "assets\app.ico")) { & $py tools\make_icon.py }

$env:PYINSTALLER_CONFIG_DIR = Join-Path $root "build\.pyinstaller-cache"
& $py -m PyInstaller --noconfirm --clean --windowed --onefile `
    --name ExpSoftware `
    --icon assets\app.ico `
    --add-data "assets;assets" `
    run.py
if ($LASTEXITCODE -ne 0) { throw "The build failed." }

# The built app must start and pass its own check (no window opens). A windowed program has no
# console, so it writes its answer to a file.
$report = Join-Path $root "dist\self-test.txt"
Remove-Item $report -ErrorAction SilentlyContinue
$test = Start-Process -FilePath "dist\ExpSoftware.exe" -ArgumentList "--self-test", "`"$report`"" -Wait -PassThru
if ($test.ExitCode -ne 0) { throw "The built app failed its self-test: $(Get-Content $report -Raw)" }

Copy-Item "dist\ExpSoftware.exe" "dist\$release" -Force
Copy-Item "dist\ExpSoftware.exe" "dist\$legacy" -Force
foreach ($file in @($release, $legacy)) {
    $hash = (Get-FileHash "dist\$file" -Algorithm SHA256).Hash.ToLower()
    Set-Content -Path "dist\$file.sha256" -Value "$hash  $file" -Encoding ascii
}
# A shortcut made before the rename points at dist\StudentOrganizer.exe: keep that file current so it
# is not left running an old build.
if (Test-Path "dist\StudentOrganizer.exe") { Copy-Item "dist\ExpSoftware.exe" "dist\StudentOrganizer.exe" -Force }

if (-not $NoShortcuts) { & (Join-Path $root "install_shortcuts.ps1") }
