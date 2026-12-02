#Requires -Version 5.1
$dest = Join-Path $env:LOCALAPPDATA 'SideKeyWin'
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) '侧键Win.lnk'

if (Test-Path $lnk) {
    Remove-Item $lnk -Force
    Write-Host '已删除桌面快捷方式。'
}
if (Test-Path $dest) {
    Remove-Item $dest -Recurse -Force
    Write-Host "已删除程序目录：$dest"
}

$cfg = Join-Path $env:APPDATA 'SideKeyWin'
if (Test-Path $cfg) {
    Write-Host "配置仍保留：$cfg（如不再使用可手动删除）"
}
Write-Host '卸载完成。'
