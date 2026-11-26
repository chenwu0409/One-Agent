# 一键验收脚本：建虚拟环境、装依赖、跑离线自检、跑回归测试
# 用法：pwsh -File scripts\verify.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "[1/5] 创建虚拟环境 .venv"
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

Write-Host "[2/5] 安装依赖（首次约 1-3 分钟）"
& ".\.venv\Scripts\python.exe" -m pip install -q --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -q -e ".[api,dev]"

Write-Host "[3/5] 初始化四层记忆"
& ".\.venv\Scripts\python.exe" -m apcore.cli init

Write-Host "[4/5] 离线自检 doctor"
& ".\.venv\Scripts\python.exe" -m apcore.cli doctor
if ($LASTEXITCODE -ne 0) { throw "doctor 未通过，先修失败项" }

Write-Host "[5/5] 回归测试"
& ".\.venv\Scripts\python.exe" -m pytest -q

Write-Host ""
Write-Host "验收通过。下一步："
Write-Host "  1) 复制 .env.example 为 .env，填入模型凭证"
Write-Host "  2) .\.venv\Scripts\python.exe -m apcore.cli run `"你的第一个任务`""
