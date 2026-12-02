#Requires -Version 5.1
$ErrorActionPreference = 'Stop'

$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA 'SideKeyWin'

Write-Host "安装目录：$dest"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
foreach ($file in 'sidekey_app.pyw', 'sidekey_core.py', 'icon.ico', 'README.md') {
    Copy-Item (Join-Path $src $file) $dest -Force
}

$python = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $python) {
    throw '未找到 python.exe。请先安装 Python 3.10+，安装时勾选 Add Python to PATH。'
}

$venvDir = Join-Path $dest '.venv'
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    Write-Host '创建独立运行环境…'
    & $python.Source -m venv $venvDir
}

Write-Host '安装依赖 pynput…'
& $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $src 'requirements.txt')
if ($LASTEXITCODE -ne 0) {
    throw '依赖安装失败，请检查网络后重试。'
}

$pythonw = Join-Path $venvDir 'Scripts\pythonw.exe'
$desktop = [Environment]::GetFolderPath('Desktop')
$lnkPath = Join-Path $desktop '侧键Win.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = '"' + (Join-Path $dest 'sidekey_app.pyw') + '"'
$shortcut.WorkingDirectory = $dest
$shortcut.IconLocation = (Join-Path $dest 'icon.ico')
$shortcut.Description = '两个鼠标侧键同时按住 = Win（可自定义预设）'
$shortcut.Save()

Write-Host '完成！桌面已创建「侧键Win」快捷方式，双击即可使用。'
