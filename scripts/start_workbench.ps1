<#
    启动 One Agent 工作台：先把后台拉起来（带真实模型的密钥），再打开桌面工作台窗口。

    用法（一般不用直接跑，桌面上的"启动 One Agent 工作台.cmd"会调它）：
        powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1

    参数：
        -Port 8000      后台端口（默认 8000）
        -NoBackend      只开界面，不动后台（后台已在跑时用）
        -KeepBackend    关掉界面后不关后台（默认关掉：谁起的后台谁负责收）

    规矩：
        - 密钥只从环境变量读，不写进任何文件、不打印；
        - 端口已经有健康的后台就直接复用，不再起第二个；
        - 谁起的后台，界面关掉时谁关掉。
#>
param(
    [int]$Port = 8000,
    [switch]$NoBackend,
    [switch]$KeepBackend
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $repo 'desktop'
$health = "http://127.0.0.1:$Port/health"

function Write-Step([string]$text) {
    Write-Host $text -ForegroundColor Cyan
}

function Test-Backend {
    try {
        $response = Invoke-WebRequest -Uri $health -TimeoutSec 2 -UseBasicParsing
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------- 密钥
# 只从环境变量取：MINIMAX_API_KEY_STARTER 是所有者发的那把，运行时映射成 MINIMAX_API_KEY。
# 两个都没有时照常开界面（功能能用），只是真实模型调用会失败。
if (-not $env:MINIMAX_API_KEY) {
    if ($env:MINIMAX_API_KEY_STARTER) {
        $env:MINIMAX_API_KEY = $env:MINIMAX_API_KEY_STARTER
        Write-Step '已从环境变量映射真实模型密钥（不打印、不落盘）。'
    } else {
        Write-Host '警告：没有找到真实模型密钥环境变量，界面能开，但真实模型调用会失败。' -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- 后台
$backend = $null
if ($NoBackend) {
    Write-Step '按要求只开界面，不动后台。'
} elseif (Test-Backend) {
    Write-Step "端口 $Port 上已经有健康的后台，直接复用。"
} else {
    Write-Step "启动后台（127.0.0.1:$Port）……"
    $python = Join-Path $repo '.venv\Scripts\python.exe'
    if (-not (Test-Path $python)) {
        Write-Host "找不到虚拟环境里的 Python：$python" -ForegroundColor Red
        exit 1
    }
    $logDir = Join-Path $env:TEMP 'oneagent-workbench'
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $backend = Start-Process -FilePath $python `
        -ArgumentList '-m', 'uvicorn', 'apcore.api:app', '--host', '127.0.0.1', '--port', "$Port" `
        -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDir 'api.out') `
        -RedirectStandardError (Join-Path $logDir 'api.err')
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Backend) { $ready = $true; break }
        if ($backend.HasExited) { break }
    }
    if (-not $ready) {
        Write-Host "后台没能在 60 秒内就绪，日志在 $logDir\api.err" -ForegroundColor Red
        Get-Content (Join-Path $logDir 'api.err') -Tail 20 -ErrorAction SilentlyContinue
        exit 1
    }
    Write-Step '后台已就绪。'
}

# ---------------------------------------------------------------- 界面
Write-Step '打开工作台窗口……'
$npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue)
if (-not $npm) {
    Write-Host '找不到 npm.cmd：工作台界面起不来。' -ForegroundColor Red
    if ($backend) { Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue }
    exit 1
}

try {
    $process = Start-Process -FilePath $npm.Source -ArgumentList 'start' -WorkingDirectory $desktop -PassThru
    $process.WaitForExit()
} finally {
    if ($backend -and -not $KeepBackend) {
        Write-Step '关掉这次启动的后台。'
        Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
    }
}
Write-Step '工作台已退出。'
