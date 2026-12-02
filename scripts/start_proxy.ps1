$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3 -m venv .venv
    } else {
        python -m venv .venv
    }
}

& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "启动 H3 -> ComfyUI 代理：http://127.0.0.1:8787"
Write-Host "ComfyUI 实例：http://10.203.3.52:8000 / 8001 / 8002"
& ".venv\Scripts\python.exe" "src\proxy.py"
