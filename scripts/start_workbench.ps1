<#
    启动 One Agent 工作台：把真实模型的密钥准备好，然后打开桌面工作台窗口。

    用法（一般不用直接跑，桌面上的"启动 One Agent 工作台.cmd"会调它）：
        powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1

    参数：
        -ExternalBackend <地址>  连到已经在跑的后台（比如别人起的），本脚本不碰它的生死
        -KeepBackend            兼容旧参数：现在由桌面应用自己管后台生死，这个开关不再有作用

    规矩：
        - 密钥只从环境变量读，不写进任何文件、不打印；
        - **后台由桌面应用的主进程管**：它自己拉起后台、等后台健康了再开窗口，
          关掉窗口时把它自己起的后台一起带走（谁起谁关）；
          所以这个脚本**不再**自己起后台——两个后台会互相抢数据目录；
        - 要连已经在跑的后台，用 -ExternalBackend <地址>，那条路不接管后台的生死。
#>
param(
    [string]$ExternalBackend = '',
    [switch]$KeepBackend
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $repo 'desktop'

function Write-Step([string]$text) {
    Write-Host $text -ForegroundColor Cyan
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

# ---------------------------------------------------------------- 界面
# 后台的生死由桌面应用自己管：它拉起后台、等后台健康了再开窗口、关窗口时带走后台。
# 这里只负责把界面拉起来。
Write-Step '打开工作台窗口（后台由桌面应用自己拉起并管理）……'
$npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue)
if (-not $npm) {
    Write-Host '找不到 npm.cmd：工作台界面起不来。' -ForegroundColor Red
    exit 1
}

$env:ONE_AGENT_WORKBENCH_URL = ''
if ($ExternalBackend) {
    # 明确连到外部后台：桌面应用不接管它的生死。
    $env:ONE_AGENT_WORKBENCH_URL = $ExternalBackend
    Write-Step "连到已在跑的后台 $ExternalBackend（不接管它的生死）。"
}

try {
    $process = Start-Process -FilePath $npm.Source -ArgumentList 'start' -WorkingDirectory $desktop -PassThru
    $process.WaitForExit()
} finally {
    Remove-Item Env:\ONE_AGENT_WORKBENCH_URL -ErrorAction SilentlyContinue
}
Write-Step '工作台已退出。'
