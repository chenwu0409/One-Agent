# 起工作台（桌面端），给所有者手动实测用。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1
#   powershell ... -SkipBuild      # 不重建前端产物（dist 已是最新时）
#   powershell ... -DataHome <目录> # 换数据目录（默认用主工作区的真实数据）
#
# 三件事必须对，否则起来的东西不是"这一版"：
#   1) PYTHONPATH 指向本分支的 src —— .pth 默认解析到主工作区的旧代码；
#   2) AP_HOME 指向真实数据目录 —— 项目、会话、待批事项都在这里；
#   3) 模型密钥只从环境变量读，不打印、不落盘、不进命令行。
param([switch]$SkipBuild, [string]$DataHome = 'F:\projects\oneagent\.agent')

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $repo 'desktop'

$env:PYTHONPATH = Join-Path $repo 'src'
$env:AP_HOME = $DataHome

if (-not $env:MINIMAX_API_KEY) {
    $starter = $env:MINIMAX_API_KEY_STARTER
    if (-not $starter) { $starter = [Environment]::GetEnvironmentVariable('MINIMAX_API_KEY_STARTER', 'User') }
    if (-not $starter) { $starter = [Environment]::GetEnvironmentVariable('MINIMAX_API_KEY_STARTER', 'Machine') }
    if ($starter) {
        $env:MINIMAX_API_KEY = $starter
        Write-Host '已从环境变量映射真实模型密钥（不打印、不落盘）。'
    } else {
        Write-Host '警告：环境变量里没有模型密钥，界面能开，真实模型调用会失败。' -ForegroundColor Yellow
    }
}

# PATH 里有一个"看起来存在、实际打不开"的目录（…\OpenAI\Codex\bin），起进程前剔掉。
$env:PATH = ($env:PATH -split ';' | Where-Object { $_ -notlike '*OpenAI\Codex\bin*' }) -join ';'

if (-not $SkipBuild) {
    Write-Host '重建前端产物……'
    Push-Location (Join-Path $repo 'desktop\ui')
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { Pop-Location; Write-Host '前端构建失败，不启动。' -ForegroundColor Red; exit 1 }
    Pop-Location
}

if (-not (Test-Path (Join-Path $repo 'desktop\ui\dist\index.html'))) {
    Write-Host '没有拿到构建产物，不启动（否则会回退旧界面）。' -ForegroundColor Red
    exit 1
}

Write-Host '打开工作台窗口（新界面）……'
Set-Location $desktop
& .\node_modules\.bin\electron.cmd . --remote-debugging-port=9333
