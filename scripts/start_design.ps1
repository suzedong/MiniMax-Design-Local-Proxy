param(
    [switch]$Restore,
    [switch]$InspectGateway,
    [ValidateSet("console", "command_line")]
    [string]$LaunchSource = "command_line"
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Adapter = Join-Path $Root "src\windows_gateway.py"
$Arguments = @($Adapter)
if ($Restore -and $InspectGateway) {
    throw "-Restore 与 -InspectGateway 不能同时使用。"
}
if ($InspectGateway) {
    $Arguments += "--inspect-gateway"
} elseif ($Restore) {
    $Arguments += "--restore"
} else {
    $Arguments += @("--launch-source", $LaunchSource)
}

$VenvDir = Join-Path $Root ".venv"
$Python = Join-Path $VenvDir "Scripts\python.exe"
if (Test-Path $Python) {
    & $Python -c "import sys; raise SystemExit(sys.version_info < (3, 10))"
    if ($LASTEXITCODE -ne 0) {
        throw "项目虚拟环境需要 Python 3.10 或更新版本；请删除 .venv 后重新运行 start_console.ps1。"
    }
    & $Python @Arguments
    exit $LASTEXITCODE
}
if (Test-Path $VenvDir) {
    throw "项目虚拟环境不完整：缺少 .venv\Scripts\python.exe；请删除 .venv 后重新运行 start_console.ps1。"
}

$PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if ($null -eq $PyLauncher) {
    throw "未找到 .venv 或 py.exe。请先运行 .\scripts\start_console.ps1 完成开发环境安装。"
}
& $PyLauncher.Source -3 -c "import sys; raise SystemExit(sys.version_info < (3, 10))"
if ($LASTEXITCODE -ne 0) {
    throw "py.exe 的 Python 3 需要 3.10 或更新版本；请安装新版 Python 或先运行 start_console.ps1 创建虚拟环境。"
}
& $PyLauncher.Source -3 @Arguments
exit $LASTEXITCODE
