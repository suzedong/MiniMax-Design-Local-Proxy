$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $Python) {
    & $Python -c "import sys; raise SystemExit(sys.version_info < (3, 10))"
    if ($LASTEXITCODE -ne 0) {
        throw "项目虚拟环境需要 Python 3.10 或更新版本；请删除 .venv 后重新运行本脚本。"
    }
} else {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
    } else {
        & python -m venv .venv
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Python)) {
        throw "创建项目虚拟环境失败，请检查 Python 3.10+ 安装。"
    }
}

& $Python -m pip install -r requirements-desktop.txt
if ($LASTEXITCODE -ne 0) {
    throw "安装桌面依赖失败，请检查网络和 Python 环境。"
}
& $Python -c "from PySide6 import QtQml, QtQuick, QtQuickControls2"
if ($LASTEXITCODE -ne 0) {
    throw "PySide6 Qt Quick 组件不可用，请检查桌面依赖安装结果。"
}

$Pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Client = Join-Path $Root "src\proxy_client.py"
if (-not (Test-Path $Pythonw)) {
    throw "项目虚拟环境缺少 pythonw.exe，无法启动桌面控制台。"
}
Start-Process -FilePath $Pythonw -ArgumentList ('"{0}"' -f $Client) -WorkingDirectory $Root
