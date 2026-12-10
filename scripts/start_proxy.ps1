$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
    } else {
        & python -m venv .venv
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Python)) {
        throw "创建项目虚拟环境失败，请检查 Python 3.10+ 安装。"
    }
}
& $Python -c "import sys; raise SystemExit(sys.version_info < (3, 10))"
if ($LASTEXITCODE -ne 0) {
    throw "项目虚拟环境需要 Python 3.10 或更新版本；请删除 .venv 后重新运行本脚本。"
}

& $Python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "启动 H3 -> ComfyUI 代理：http://127.0.0.1:8787"
Write-Host "ComfyUI 实例：http://10.203.3.52:8000 / 8001 / 8002"
& $Python "src\proxy.py"
