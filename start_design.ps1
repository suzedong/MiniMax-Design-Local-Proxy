[CmdletBinding()]
param(
    [switch]$Restore,
    [ValidateSet("console", "command_line")]
    [string]$LaunchSource = "command_line"
)
$ErrorActionPreference = "Stop"
$ProxyUrl = "http://127.0.0.1:8787"
$Design = Join-Path $env:LOCALAPPDATA "Programs\MiniMax Design\current\MiniMax Design.exe"
if (-not (Test-Path $Design)) {
    throw "未找到 MiniMax Design：$Design"
}

$Running = Get-Process | Where-Object { $_.Path -eq $Design }
if ($Running) {
    Write-Warning "MiniMax Design 已在运行。请先完全退出（包括托盘），再运行此脚本，否则环境变量不会生效。"
    exit 1
}

$Gateway = Join-Path (Split-Path $Design) "resources\gateway\dist\main.js"
if (-not (Test-Path $Gateway)) {
    throw "未找到客户端网关文件：$Gateway"
}
$Original = "cloudGateway:{baseUrl:(process.env.CLOUD_GATEWAY_BASE_URL??"
$Patched = "cloudGateway:{baseUrl:(process.env.HILO_LOCAL_CLOUD_GATEWAY_BASE_URL??process.env.CLOUD_GATEWAY_BASE_URL??"
$Backup = "$Gateway.bak"
$Content = [IO.File]::ReadAllText($Gateway)

if ($Restore) {
    if (-not (Test-Path $Backup)) {
        Write-Warning "未找到网关备份文件，无法恢复：$Backup"
        exit 1
    }
    Copy-Item -LiteralPath $Backup -Destination $Gateway -Force
    Write-Host "已从备份恢复客户端网关文件：$Gateway"
    Write-Host "备份仍保留在：$Backup"
    exit 0
}

# 启动前确认本地代理可用，避免 Design 指向不可用网关。
try {
    $Health = Invoke-RestMethod -Uri "$ProxyUrl/__proxy/health" -TimeoutSec 3
} catch {
    throw "本地代理未响应：$ProxyUrl/__proxy/health。请先通过控制台启动代理；无界面运行时可使用 .\start_proxy.ps1。"
}
if (-not $Health -or $Health.status -ne "ok") {
    throw "本地代理健康检查异常：$ProxyUrl/__proxy/health"
}

if ($Content.Contains($Original)) {
    # 主进程会把内部网关的 CLOUD_GATEWAY_BASE_URL 覆盖为官方地址，增加可选的本地覆盖变量。
    Copy-Item -LiteralPath $Gateway -Destination $Backup -Force
    Write-Host "已备份原始网关文件：$Backup"
    [IO.File]::WriteAllText($Gateway, $Content.Replace($Original, $Patched), [Text.UTF8Encoding]::new($false))
    if (-not ([IO.File]::ReadAllText($Gateway)).Contains($Patched)) {
        throw "补丁写入后校验失败：$Gateway"
    }
} elseif ($Content.Contains($Patched)) {
    Write-Host "客户端网关兼容修改已存在，跳过补丁。"
} else {
    throw "客户端网关配置代码已变化，无法安全应用本地代理兼容修改：$Gateway"
}

$env:CLOUD_GATEWAY_BASE_URL = $ProxyUrl
$env:HILO_LOCAL_CLOUD_GATEWAY_BASE_URL = $ProxyUrl
Write-Host "CLOUD_GATEWAY_BASE_URL=$env:CLOUD_GATEWAY_BASE_URL"
$Started = Start-Process -FilePath $Design -WorkingDirectory (Split-Path $Design) -PassThru
$StartedAt = $Started.StartTime.ToUniversalTime().ToString("o", [Globalization.CultureInfo]::InvariantCulture)
$LaunchRecord = @{
    pid = $Started.Id
    started_at = $StartedAt
    proxy_url = $env:HILO_LOCAL_CLOUD_GATEWAY_BASE_URL
    launch_source = $LaunchSource
} | ConvertTo-Json -Compress
$RecordPath = Join-Path $env:TEMP "minimax_h3_proxy.design.json"
[IO.File]::WriteAllText($RecordPath, $LaunchRecord, [Text.UTF8Encoding]::new($false))
