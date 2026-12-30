# 서브 PC 에 루리웹 수집을 설치 (Windows PowerShell 5.1 이상, 관리자 권한 필요 없음)
# 다시 실행해도 됨: 이미 된 단계는 건너뛰고 예약 작업은 새로 등록
param(
    # AppData 아래는 쓰지 않음: Microsoft Store 판 Python 이 그곳에 쓰는 파일을 다른 폴더로 돌림
    [string]$Dir = (Join-Path $env:USERPROFILE 'digimon-ruliweb'),
    [string]$Repo = 'aud9855/digimon-feed',
    [string]$RepoUrl = '',     # 시험용: 다른 주소를 주면 배포 키 단계를 건너뜀
    [switch]$NoTask            # 시험용: 예약 작업을 등록하지 않음
)
$ErrorActionPreference = 'Stop'
$TaskName = 'DigimonRuliweb'
$Utf8 = New-Object System.Text.UTF8Encoding($false)
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Write-Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Stop-Install($text) { Write-Host "`n[중단] $text" -ForegroundColor Red; exit 1 }
function Invoke-Native([string]$What, [scriptblock]$Command) {
    # git 등은 진행 상황을 stderr 로 내보내므로 종료 코드로만 성공 여부를 판단
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Command | Out-Host } finally { $ErrorActionPreference = $old }
    if ($LASTEXITCODE -ne 0) { Stop-Install "$What 실패 (코드 $LASTEXITCODE)" }
}

Write-Step '1/6 필요한 프로그램 확인'
$git = Get-Command git.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $git) { Stop-Install "Git 이 없습니다. 아래를 실행하고 PowerShell 을 새로 연 뒤 다시 실행하세요.`n  winget install --id Git.Git -e" }
$python = $null
foreach ($c in @(Get-Command py.exe, python.exe -All -ErrorAction SilentlyContinue)) {
    # Microsoft Store 로 보내기만 하는 가짜 python.exe 는 실제로 실행해 봐서 거름
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $v = & $c.Source -c "import sys; print(sys.version_info >= (3, 9))" 2>$null
    $ErrorActionPreference = $old
    if ("$v".Trim() -eq 'True') { $python = $c.Source; break }
}
if (-not $python) { Stop-Install "Python 3.9 이상이 없습니다. 아래를 실행하고 PowerShell 을 새로 연 뒤 다시 실행하세요.`n  winget install --id Python.Python.3.12 -e" }
Write-Host "Git: $($git.Source)`nPython: $python"

Write-Step '2/6 루리웹 접속 확인'
try {
    $r = Invoke-WebRequest 'https://bbs.ruliweb.com/news/board/1003' -UseBasicParsing -TimeoutSec 20 -UserAgent 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
    Write-Host "접속됨 (HTTP $($r.StatusCode))"
} catch { Stop-Install "이 PC 에서도 루리웹에 접속되지 않습니다: $($_.Exception.Message)" }

New-Item -ItemType Directory -Force $Dir | Out-Null
$code = Join-Path $Dir 'code'
$sshCommand = ''
if (-not $RepoUrl) {
    Write-Step '3/6 GitHub 배포 키 (이 저장소에만 쓸 수 있는 키)'
    $RepoUrl = "git@github.com:$Repo.git"
    $key = Join-Path $Dir 'deploy_key'
    if (-not (Test-Path $key)) {
        $keygen = Get-Command ssh-keygen.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source
        for ($up = Split-Path $git.Source; $up -and -not $keygen; $up = Split-Path $up) {   # Git 에 들어 있는 것
            $try = Join-Path $up 'usr\bin\ssh-keygen.exe'
            if (Test-Path $try) { $keygen = $try }
        }
        if (-not $keygen) { Stop-Install 'ssh-keygen 을 찾지 못했습니다. Git 을 다시 설치해 주세요.' }
        Invoke-Native '키 만들기' { & $keygen -q -t ed25519 -N '""' -C 'digimon-ruliweb-sub-pc' -f $key }
    }
    # GitHub 서버의 키는 GitHub 가 https 로 알려 주는 값만 믿음
    $meta = Invoke-RestMethod 'https://api.github.com/meta' -UseBasicParsing -TimeoutSec 20
    $known = Join-Path $Dir 'known_hosts'
    [IO.File]::WriteAllText($known, (($meta.ssh_keys | ForEach-Object { "github.com $_" }) -join "`n") + "`n", $Utf8)
    $conf = Join-Path $Dir 'ssh_config'
    $lines = @('Host github.com', "  IdentityFile `"$($key -replace '\\','/')`"", '  IdentitiesOnly yes',
        "  UserKnownHostsFile `"$($known -replace '\\','/')`"", '  StrictHostKeyChecking yes', '  BatchMode yes', '  ConnectTimeout 20')
    [IO.File]::WriteAllText($conf, ($lines -join "`n") + "`n", $Utf8)
    $sshCommand = "ssh -F `"$($conf -replace '\\','/')`""
    $env:GIT_SSH_COMMAND = $sshCommand

    $pub = (Get-Content "$key.pub" -Raw).Trim()
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    & $git.Source ls-remote --heads $RepoUrl 2>$null | Out-Null
    $registered = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $old
    if (-not $registered) {
        try { Set-Clipboard $pub } catch {}
        Write-Host "아래 공개 키를 GitHub 에 등록하세요 (클립보드에 복사해 뒀습니다).`n`n$pub`n"
        Write-Host "  1. 열리는 페이지에서 Title 에 '서브 PC', Key 에 붙여넣기"
        Write-Host "  2. 'Allow write access' 를 꼭 체크하고 Add key" -ForegroundColor Yellow
        Start-Process "https://github.com/$Repo/settings/keys/new"
        Read-Host '등록했으면 Enter' | Out-Null
    } else { Write-Host '이미 등록된 키를 사용합니다.' }
} else { Write-Step '3/6 배포 키 건너뜀 (시험용 주소)' }

Write-Step '4/6 코드 받기'
if (-not (Test-Path (Join-Path $code '.git'))) {
    # 수집 코드(scraper)만 받음. 데이터·화면 파일은 받지 않음
    Invoke-Native '코드 받기' { & $git.Source clone --quiet --depth 1 --single-branch --branch main --filter=blob:none --sparse $RepoUrl $code }
    Invoke-Native '폴더 설정' { & $git.Source -C $code sparse-checkout set scraper }
}
if ($sshCommand) { Invoke-Native 'ssh 설정' { & $git.Source -C $code config core.sshCommand $sshCommand } }
$env:GIT_SSH_COMMAND = $null

Write-Step '5/6 Python 준비와 첫 수집 (1~2분)'
$venv = Join-Path $Dir 'venv'
$vpy = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $vpy)) { Invoke-Native 'venv 만들기' { & $python -m venv $venv } }
$env:PYTHONIOENCODING = 'utf-8'
$oldEncoding = [Console]::OutputEncoding
try {
    try { [Console]::OutputEncoding = $Utf8 } catch {}
    Invoke-Native '라이브러리 설치' { & $vpy -m pip install --quiet --disable-pip-version-check -r (Join-Path $code 'scraper\requirements.txt') }
    $script = Join-Path $code 'scraper\collect_ruliweb.py'
    Invoke-Native '첫 수집' { & $vpy $script --update }
} finally { try { [Console]::OutputEncoding = $oldEncoding } catch {} }

Write-Step '6/6 예약 작업 등록 (3시간마다)'
$log = Join-Path $Dir 'ruliweb.log'
$action = New-ScheduledTaskAction -Execute (Join-Path $venv 'Scripts\pythonw.exe') -Argument "`"$script`" --update --log `"$log`"" -WorkingDirectory $Dir
# GitHub 수집(매 3시간 23분)보다 조금 먼저
$trigger = New-ScheduledTaskTrigger -Once -At ([DateTime]::Today.AddMinutes(5)) -RepetitionInterval (New-TimeSpan -Hours 3)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
if ($NoTask) { Write-Host '등록하지 않음 (-NoTask)' }
else {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description '루리웹 디지몬 글을 수집해 GitHub 에 올림' -Force | Out-Null
    Write-Host "등록됨: $TaskName"
}
Write-Host "`n설치 완료. 기록: $log" -ForegroundColor Green
