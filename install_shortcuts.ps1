# Creates Start Menu and Desktop shortcuts for ExpSoftware.
# Uses the built exe if it exists (dist\ExpSoftware.exe),
# otherwise launches the source with pythonw.exe (no console window).
#
# Run:  powershell -ExecutionPolicy Bypass -File install_shortcuts.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$name = "ExpSoftware"
$oldName = "Student Organizer"   # the shortcut name before the rename
$icon = Join-Path $root "assets\app.ico"
$exe  = Join-Path $root "dist\ExpSoftware.exe"

if (Test-Path $exe) {
    $target = $exe
    $arguments = ""
    $workdir = Split-Path -Parent $exe
} else {
    $pythonw = $null
    try { $pythonw = (& py -c "import sys,os; print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))") } catch {}
    if (-not $pythonw -or -not (Test-Path $pythonw)) {
        $python = (Get-Command python -ErrorAction Stop).Source
        $pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
    }
    if (-not (Test-Path $pythonw)) { throw "Couldn't find pythonw.exe. Is Python installed?" }
    $target = $pythonw
    $arguments = "`"" + (Join-Path $root "ExpSoftware.pyw") + "`""
    $workdir = $root
}

$shell = New-Object -ComObject WScript.Shell
$places = @(
    [Environment]::GetFolderPath("Programs"),
    [Environment]::GetFolderPath("Desktop")
)
foreach ($dir in $places) {
    # Shortcuts made under the app's earlier, longer name ("<something> Student Organizer").
    Get-ChildItem -Path $dir -Filter "* $oldName.lnk" -ErrorAction SilentlyContinue | ForEach-Object {
        Remove-Item $_.FullName
        Write-Host "Removed old shortcut: $($_.FullName)"
    }
    $before = Join-Path $dir "$oldName.lnk"
    if (Test-Path $before) {
        Remove-Item $before
        Write-Host "Replaced the shortcut made under the old name: $before"
    }
    $lnk = $shell.CreateShortcut((Join-Path $dir "$name.lnk"))
    $lnk.TargetPath = $target
    $lnk.Arguments = $arguments
    $lnk.WorkingDirectory = $workdir
    if (Test-Path $icon) { $lnk.IconLocation = $icon }
    $lnk.Description = "Track tutoring meetings, parent messages and practice problems"
    $lnk.Save()
    Write-Host "Created shortcut: $(Join-Path $dir "$name.lnk")"
}
Write-Host "`nDone. Search 'ExpSoftware' in the Start menu, or use the Desktop icon. You can right-click it to pin to the taskbar."
