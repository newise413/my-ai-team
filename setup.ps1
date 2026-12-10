# my-ai-team 세팅 (Windows PowerShell)
# 사용법: powershell -ExecutionPolicy Bypass -File setup.ps1 [-Preset creator] [-Engine claude] [-Repo owner/name] [-Modules bridge,agents] [-DryRun]
param(
  [string]$Preset = "creator",
  [string]$Engine = "claude",
  [string]$Repo = "",
  [string]$Modules = "",
  [switch]$DryRun,
  [switch]$NoToken
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
function Say($m) { Write-Host $m }
function Do($script) { if ($DryRun) { Say "[dry] $script" } else { Invoke-Expression $script } }

Say "── my-ai-team setup ─────────────────────────────"

$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { Write-Error "python 이 필요합니다 (3.9+). https://python.org"; exit 1 }
Say "• Python: $($py.Source)"

if (-not (Test-Path ".venv")) { Do "python -m venv .venv" }
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPy) {
  Do "& '$venvPy' -m pip install -q --upgrade pip"
  Do "& '$venvPy' -m pip install -q -r requirements.txt"
  Say "• .venv 준비 완료 (Flask)"
} else {
  Say "! venv 를 만들지 못했습니다 — 시스템 python 으로 계속합니다."
}

$ghOk = $false
try { gh api user --jq .login 2>$null | Out-Null; if ($LASTEXITCODE -eq 0) { $ghOk = $true } } catch { }
$token = ""
if (-not $NoToken -and -not $ghOk -and $env:GITHUB_TOKEN) { $token = $env:GITHUB_TOKEN }
if (-not $Repo) {
  try {
    $url = (git remote get-url origin 2>$null)
    if ($url) { $Repo = ($url -replace '^git@github.com:', '' -replace '^https://github.com/', '' -replace '\.git$', '') }
  } catch { }
}

if (-not (Test-Path ".env")) { New-Item -ItemType File -Name ".env" | Out-Null }
function AddEnv($key, $value) {
  if (-not $value) { return }
  $existing = Select-String -Path ".env" -Pattern "^$key=" -Quiet
  if ($existing) { return }
  if ($DryRun) { Say "[dry] .env += $key=***" } else { Add-Content -Path ".env" -Value "$key=$value" }
}
AddEnv "WB_PRESET" $Preset
AddEnv "WB_DEFAULT_ENGINE" $Engine
AddEnv "WB_REPO" $Repo
AddEnv "WB_MODULES" $Modules
AddEnv "GITHUB_TOKEN" $token
Say ("• .env 확인 (" + $(if ($ghOk) { "gh 로그인 감지 — 토큰을 저장하지 않음" } elseif ($token) { "GITHUB_TOKEN 사용" } else { "토큰 없음 — 데모/로컬 브리지로 동작" }) + ")")

if (-not $DryRun) {
  $env:PYTHONPATH = $PSScriptRoot
  try {
    if (Test-Path $venvPy) { & $venvPy -c "from server.config import WorkbenchConfig; from server.jobs import JobStore; from server.board import BoardService; from server.github import GitHub; c=WorkbenchConfig.load(); s=BoardService(c, JobStore(c.data_dir,c), GitHub(token=c.github_token)); s.seed_demo() if s.mode=='demo' else None; print('mode:', s.mode)" }
    else { python -c "from server.config import WorkbenchConfig; print('mode check ok')" }
  } catch { Say "! 데모 브리지 생성은 첫 실행 때 자동으로 됩니다." }
}

Write-Host ""
Write-Host "다음:"
Write-Host "  .\run.ps1                 작업대 열기 → http://127.0.0.1:8787"
Write-Host "  .venv\Scripts\python -m server worker   (다른 창) AI 발주 실행"
Write-Host ""
Write-Host "프리셋 $Preset · 엔진 $Engine $(if ($Repo) { "· 저장소 $Repo" })"
Write-Host "처음 화면의 30초 인터뷰에서 목적·AI 툴·모듈을 고르면 세팅이 바로 적용됩니다."
