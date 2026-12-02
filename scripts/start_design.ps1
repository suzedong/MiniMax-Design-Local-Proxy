param(
    [switch]$Restore,
    [ValidateSet("console", "command_line")]
    [string]$LaunchSource = "command_line"
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Adapter = Join-Path $Root "src\windows_gateway.py"
$Arguments = @($Adapter)
if ($Restore) {
    $Arguments += "--restore"
} else {
    $Arguments += @("--launch-source", $LaunchSource)
}

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $Python) {
    & $Python @Arguments
    exit $LASTEXITCODE
}

$PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if ($null -eq $PyLauncher) {
    throw "未找到 .venv 或 py.exe。请先运行 .\scripts\start_console.ps1 完成开发环境安装。"
}
& $PyLauncher.Source -3 @Arguments
exit $LASTEXITCODE
