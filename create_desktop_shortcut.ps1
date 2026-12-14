$appDir = $PSScriptRoot
$desktopDir = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktopDir 'NoteDrop AI.lnk'
$targetVbs = Join-Path $appDir 'start_silent.vbs'
$icoPath = Join-Path $appDir 'note_sorter.ico'

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($shortcutPath)
$sc.TargetPath = 'wscript.exe'
$sc.Arguments = "`"$targetVbs`""
$sc.WorkingDirectory = $appDir
if (Test-Path $icoPath) {
    $sc.IconLocation = "$icoPath,0"
}
$sc.Description = '启动 NoteDrop AI 桌面学习笔记投递小组件'
$sc.Save()
Write-Output "CREATED: $shortcutPath"
