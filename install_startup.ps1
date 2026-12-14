param(
    [switch]$Remove
)

$appDir = $PSScriptRoot
$startupDir = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupDir 'NoteDrop AI.lnk'
$targetVbs = Join-Path $appDir 'start_silent.vbs'
$icoPath = Join-Path $appDir 'note_sorter.ico'

if ($Remove) {
    if (Test-Path $shortcutPath) {
        Remove-Item $shortcutPath -Force
        Write-Output "REMOVED: $shortcutPath"
    } else {
        Write-Output "NOT_FOUND: $shortcutPath"
    }
    exit 0
}

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($shortcutPath)
$sc.TargetPath = 'wscript.exe'
$sc.Arguments = "`"$targetVbs`""
$sc.WorkingDirectory = $appDir
if (Test-Path $icoPath) {
    $sc.IconLocation = "$icoPath,0"
}
$sc.Description = 'NoteDrop AI - 桌面学习笔记智能归档与飞书同步助手'
$sc.Save()
Write-Output "INSTALLED: $shortcutPath"
