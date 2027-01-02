<#
.SYNOPSIS
  알림 위젯의 "노션 작성" 버튼이 부르는 실행기(2027-01-02). 수락한 공고 한 건을 job-posting · company-research 로 정리하고
  Notion "취업" 페이지 아래에 `이력서 | 회사 직무` 페이지를 만든다. 사용자가 버튼을 눌렀을 때만 돈다.
.DESCRIPTION
  - 볼트 폴더에서 `claude -p` 를 화면 없이 돌린다. 허용 규칙은 아래 $allow/$deny 로 좁혀 준다.
    Notion 은 검색·읽기·페이지 만들기·고치기만 허용하고 삭제·이동은 막는다. Notes/ 읽기와 수정, 현황표 직접 수정, 삭제 명령은 막는다.
  - 결과(성공·실패, 페이지 주소)는 apply_state.py 가 `_widget/노션 페이지.json` 에 적고, 전체 출력은 `_scan-cache/apply/` 에 남긴다.
.PARAMETER Vault      볼트 폴더
.PARAMETER Key        현황표 줄(공고 ID, 없으면 회사|직무)
.PARAMETER ConfigDir  Claude Code 설정 폴더(계정). 비우면 예약 수집 작업(job-compass-scan)에 등록한 값을 쓴다
.PARAMETER Marked     위젯이 이미 '작성 중'으로 표시해 둔 경우
.PARAMETER DryRun     claude 를 부르지 않고 명령만 출력한다
#>
param(
  [Parameter(Mandatory = $true)][string]$Vault,
  [Parameter(Mandatory = $true)][string]$Key,
  [string]$ConfigDir = '',
  [int]$TimeoutMinutes = 30,
  [switch]$Marked,
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Vault -PathType Container)) { throw "볼트 폴더가 없습니다: $Vault" }
$Vault = (Resolve-Path -LiteralPath $Vault).Path
if ($Key -match '[\r\n"`]') { throw "키에 쓸 수 없는 글자가 있습니다" }
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$utf8 = New-Object System.Text.UTF8Encoding $false
try { [Console]::OutputEncoding = $utf8 } catch { }

if (-not $ConfigDir) {
  $task = Get-ScheduledTask -TaskName 'job-compass-scan' -ErrorAction SilentlyContinue
  if ($task -and ($task.Actions[0].Arguments -match '-ConfigDir "([^"]+)"')) { $ConfigDir = $Matches[1] }
}
if ($ConfigDir -and -not (Test-Path -LiteralPath $ConfigDir -PathType Container)) { throw "설정 폴더가 없습니다: $ConfigDir" }

$prompt = @"
위젯의 '노션 작성' 버튼으로 실행한 무인 작업입니다. 질문하지 말고, 명령은 스킬에 적힌 한 줄 명령을 그대로 쓰세요(셸 변수·cd·&&·파이프·리디렉션 없이).
대상은 현황표(Areas/취업/지원 현황.md)에서 공고 ID(또는 회사|직무)가 $Key 인 한 줄입니다.
.claude/skills/_공용/references/notion-공고페이지.md 를 읽고 그 순서대로 하세요.
마지막 줄에는 이번에 새로 만든 Notion 페이지 주소를(기존 페이지 주소는 안 됨) 'NOTION_URL: <주소>' 형식으로만 적으세요. 실패하면 'NOTION_FAIL: <이유 한 줄>' 을 적으세요.
"@
$allow = @(
  'Skill', 'Glob', 'Grep', 'WebFetch', 'WebSearch',
  'Read(.claude/skills/**)', 'Read(Areas/취업/**)', 'Read(Projects/SecondBrain/wiki/**)', 'Read(Projects/SecondBrain/raw/채용공고/**)',
  'Read(Projects/SecondBrain/raw/기업조사/**)', 'Read(Projects/SecondBrain/output/**)',
  'Edit(Projects/SecondBrain/raw/채용공고/**)', 'Edit(Projects/SecondBrain/raw/기업조사/**)', 'Edit(Projects/SecondBrain/wiki/채용공고_*)',
  'Edit(Projects/SecondBrain/wiki/기업조사_*)', 'Edit(Projects/SecondBrain/wiki/index.md)', 'Edit(Projects/SecondBrain/output/**)',
  'Edit(Areas/취업/_scan-cache/**)', 'Edit(Areas/취업/_백업/**)', 'Edit(Areas/취업/마감 캘린더.md)', 'Edit(Areas/취업/내보내기/**)',
  'Bash(python -I -X utf8 .claude/skills/_공용/scripts/*)', 'Bash(curl *)', 'Bash(perl *)', 'Bash(mkdir -p *)', 'Bash(date *)',
  'mcp__claude_ai_Notion__notion-search', 'mcp__claude_ai_Notion__notion-fetch',
  'mcp__claude_ai_Notion__notion-create-pages', 'mcp__claude_ai_Notion__notion-update-page'
)
$deny = @(
  'Read(Notes/**)', 'Edit(Notes/**)', 'Edit(.claude/**)', 'Edit(Areas/취업/지원 현황.md)', 'Edit(Projects/SecondBrain/wiki/내경험_*)',
  'Bash(rm *)', 'Bash(rmdir *)', 'Bash(del *)', 'PowerShell(Remove-Item *)',
  'mcp__claude_ai_Notion__notion-delete-pages', 'mcp__claude_ai_Notion__notion-move-pages', 'mcp__claude_ai_Notion__notion-delete-databases'
)
$claudeArgs = @('-p', '--permission-mode', 'default', '--allowedTools') + $allow + @('--disallowedTools') + $deny

if ($DryRun) {
  Write-Output "[미리보기] 볼트: $Vault"
  Write-Output "[미리보기] 설정 폴더(계정): $ConfigDir"
  Write-Output "[미리보기] claude $($claudeArgs -join ' ')"
  Write-Output $prompt
  exit 0
}

$python = (Get-Command python -ErrorAction Stop).Source
function Invoke-State([string]$State, [string]$Url = '', [string]$Note = '') {
  $a = @('-I', '-X', 'utf8', (Join-Path $here 'apply_state.py'), 'set', "--key=$Key", "--state=$State", "--url=$Url", "--note=$Note")
  & $python @a | Out-Null
}
Push-Location $Vault
try {
  if (-not $Marked) {
    Invoke-State 'writing'
    if ($LASTEXITCODE -ne 0) { Write-Output '이미 작성 중이거나 만든 페이지가 있거나, 대상 줄이 없습니다'; exit 3 }
  }
  $url = ''; $why = ''; $result = ''
  try {
    $claude = (Get-Command claude -ErrorAction Stop).Source
    $job = Start-Job -ScriptBlock {
      param($c, $a, $v, $cfg, $text)
      $enc = New-Object System.Text.UTF8Encoding $false
      [Console]::OutputEncoding = $enc; $OutputEncoding = $enc
      if ($cfg) { $env:CLAUDE_CONFIG_DIR = $cfg }
      Set-Location $v
      $text | & $c @a 2>&1 | Out-String
    } -ArgumentList $claude, $claudeArgs, $Vault, $ConfigDir, $prompt
    if (-not (Wait-Job $job -Timeout ($TimeoutMinutes * 60))) { Stop-Job $job; $why = "시간 초과($TimeoutMinutes 분)" }
    else { $result = [string](Receive-Job $job) }
    Remove-Job $job -Force
    $m = [regex]::Matches($result, 'NOTION_URL:\s*<?(https://[^\s>)]+)')
    if ($m.Count) { $url = $m[$m.Count - 1].Groups[1].Value }
    elseif (-not $why) { $f = [regex]::Match($result, 'NOTION_FAIL:\s*(.+)'); $why = if ($f.Success) { $f.Groups[1].Value.Trim() } else { '페이지 주소를 받지 못함' } }
  } catch { $why = "$_" }
  $logDir = Join-Path $Vault 'Areas\취업\_scan-cache\apply'
  New-Item -ItemType Directory -Force -Path $logDir | Out-Null
  [System.IO.File]::WriteAllText((Join-Path $logDir ((Get-Date).ToString('yyyyMMdd-HHmmss') + '.log')), "$Key`r`n$why`r`n$result", $utf8)
  if ($url) { Invoke-State 'done' $url } else { Invoke-State 'failed' '' ($why -replace '[\r\n"]', ' ') }
  try { & $python -I -X utf8 (Join-Path $here 'dashboard.py') today --write | Out-Null } catch { }
} finally { Pop-Location }
