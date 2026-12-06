<#
.SYNOPSIS
  `/job-scan` 무인 실행을 Windows 작업 스케줄러에 등록/해제한다. 기본은 미리보기(아무것도 등록하지 않음).
.DESCRIPTION
  - 트리거 3개: ① 매일 정해진 시각(기본 08:00) ② 절전에서 깨어날 때(덮개를 열 때) ③ 로그온 때(껐다 켠 경우, 하루 이상 꺼 둔 경우).
    ②·③은 `run_scan.ps1 -Guard` 덕에 "가장 최근 08:00 이후 수집이 이미 있으면" 건너뛰므로 하루 1회만 돈다.
    ("예약된 시작을 놓친 경우 가능한 한 빨리 실행"도 켠다. 인터넷이 연결될 때까지 기다렸다 실행한다.)
  - 전원 설정·덮개 동작 등 PC 설정은 바꾸지 않는다(스케줄러의 "절전 해제" 옵션도 쓰지 않는다 — 깨어난 뒤에 도는 것만 한다).
  - 등록은 사용자 계정으로만(관리자 권한 불필요), 같은 이름 작업이 이미 있으면 -Apply 전에 알린다.
  - 미시험: Modern Standby에서 "놓친 실행 보충"이 실제로 동작하는지, 무인 실행의 로그인 계정.
.PARAMETER Vault   실행할 볼트 폴더
.PARAMETER Time    매일 실행 시각(HH:mm)
.PARAMETER Apply   실제로 등록한다
.PARAMETER Unregister  등록된 작업을 지운다(-Apply 와 함께)
.PARAMETER ConfigDir   Claude Code 설정 폴더(계정). 작업 스케줄러는 터미널 환경 변수를 물려받지 않으므로, 기본 폴더(~\.claude)가 아닌 계정으로
                       돌리려면 이 값을 준다. 비우면 기본 폴더의 계정으로 실행된다.
#>
param(
  [Parameter(Mandatory = $true)][string]$Vault,
  [string]$ConfigDir = '',
  [string]$Time = '08:00',
  [switch]$Apply,
  [switch]$Unregister,
  [string]$TaskName = 'job-compass-scan'
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$runner = Join-Path $here 'run_scan.ps1'
if (-not (Test-Path -LiteralPath $runner)) { throw "run_scan.ps1 을 찾을 수 없습니다: $runner" }
$Vault = (Resolve-Path -LiteralPath $Vault).Path
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue

if ($Unregister) {
  if (-not $existing) { Write-Output "등록된 작업이 없습니다: $TaskName"; exit 0 }
  if ($Apply) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false; Write-Output "작업을 지웠습니다: $TaskName" }
  else { Write-Output "[미리보기] 작업 '$TaskName' 을 지웁니다. 실제로 지우려면 -Apply" }
  exit 0
}

# -WindowStyle Hidden: 검은 창이 떠 있다가 사용자가 닫으면 실행이 중간에 끊긴다(2026-11-02 결과 0xC000013A). 창을 숨겨 그 경우를 막는다
$arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$runner`" -Vault `"$Vault`" -Guard -DailyAt $Time"
if ($ConfigDir) {
  if (-not (Test-Path -LiteralPath $ConfigDir -PathType Container)) { throw "설정 폴더가 없습니다: $ConfigDir" }
  $ConfigDir = (Resolve-Path -LiteralPath $ConfigDir).Path
  $arg += " -ConfigDir `"$ConfigDir`""
}
Write-Output "작업 이름: $TaskName"
Write-Output "실행: powershell.exe $arg"
Write-Output ("설정 폴더(계정): " + $(if ($ConfigDir) { $ConfigDir } else { '기본 폴더(~\.claude) — 다른 계정이면 -ConfigDir 필요' }))
Write-Output "트리거: 매일 $Time · 절전 해제 때 · 로그온 때 (하루 1회만 — 가장 최근 $Time 이후 수집이 있으면 건너뜀) · 놓친 실행 보충 · 전원 설정은 바꾸지 않음 · 중복 실행 안 함 · 제한 30분"
if ($existing) { Write-Output "※ 같은 이름의 작업이 이미 있습니다(-Apply 하면 덮어씁니다)." }
if (-not $Apply) { Write-Output "[미리보기] 등록하지 않았습니다. 등록하려면 -Apply"; exit 0 }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
$daily = New-ScheduledTaskTrigger -Daily -At $Time
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$($env:USERDOMAIN)\$($env:USERNAME)"
$logon.Delay = 'PT1M'
# 절전 해제 트리거: 시스템 로그의 Power-Troubleshooter 이벤트 1(절전에서 깨어남). 네트워크가 다시 붙을 시간을 주려고 1분 늦춘다
$wake = New-CimInstance -CimClass (Get-CimClass -Namespace Root/Microsoft/Windows/TaskScheduler -ClassName MSFT_TaskEventTrigger) -ClientOnly
$wake.Enabled = $true
$wake.Delay = 'PT1M'
$wake.Subscription = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and EventID=1]]</Select></Query></QueryList>'
$trigger = @($daily, $wake, $logon)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description 'job-compass: /job-scan 무인 실행(개인용)' -Force | Out-Null
Write-Output "등록했습니다: $TaskName (매일 $Time + 절전 해제 + 로그온)"
