# 서브 PC 루리웹 수집

GitHub Actions 서버에서는 루리웹 접속이 시간 초과로 실패해서, 집에 있는 Windows PC가 루리웹만 대신 수집합니다.

```
서브 PC (3시간마다)  collect_ruliweb.py ──> ruliweb-data 브랜치의 ruliweb.json
                     올라오면 바로 ↓ (start-scrape.yml)
GitHub Actions       scrape.yml ──> 그 파일을 받아 crawl.py 가 피드 전체를 수집하고 합침
```

- 서브 PC는 `ruliweb-data` 브랜치에만 올리고 `main`은 고치지 않습니다.
- 글을 올릴 때마다 GitHub 수집이 바로 시작됩니다. 서브 PC가 꺼져 있으면 GitHub 예약(자주 밀림)으로만 돕니다.
- 서브 PC는 실행할 때마다 `main`의 코드를 받습니다. 새 코드는 그다음 실행부터 쓰입니다.
- 최근 14일치 글을 올려 두므로 GitHub 수집이 잠시 멈춰도 빠지지 않습니다.
- PC가 꺼져 있었으면 다음 실행 때 마지막 성공 시각까지 거슬러 받습니다. 게시판마다 최대 10페이지라, 글이 많은 콘솔 게시판은 약 3일치가 한계입니다.
- 12시간 넘게 소식이 없으면 앱의 수집 상태에 루리웹 오류로 표시됩니다.

## 설치 (서브 PC에서 한 번)

1. PowerShell을 열고(관리자 아님) 아래를 붙여넣습니다.
   ```powershell
   Invoke-WebRequest https://raw.githubusercontent.com/aud9855/digimon-feed/main/sub-pc/install.ps1 -OutFile $env:TEMP\install-ruliweb.ps1 -UseBasicParsing
   powershell -ExecutionPolicy Bypass -File $env:TEMP\install-ruliweb.ps1
   ```
2. Git이나 Python이 없다고 나오면 화면에 나온 `winget` 명령을 실행하고, PowerShell을 새로 연 뒤 1번을 다시 합니다.
3. 중간에 열리는 GitHub 페이지에 키를 붙여넣고 **Allow write access**를 체크해 추가한 다음, PowerShell에서 Enter를 누릅니다.

예약 작업은 Windows에 로그인되어 있을 때만 돕니다(화면 잠금은 괜찮음). 재부팅 뒤에는 한 번 로그인해야 합니다.

## 확인과 제거

```powershell
Start-ScheduledTask DigimonRuliweb                              # 지금 한 번 실행
Get-Content $env:USERPROFILE\digimon-ruliweb\ruliweb.log -Tail 20 -Encoding UTF8   # 기록 보기
```

```powershell
Unregister-ScheduledTask DigimonRuliweb -Confirm:$false         # 제거
Remove-Item -Recurse -Force $env:USERPROFILE\digimon-ruliweb
```
제거한 뒤에는 저장소 Settings → Deploy keys에서 키를, 브랜치 목록에서 `ruliweb-data`를 지웁니다. 브랜치가 없으면 GitHub가 루리웹을 다시 직접 수집합니다.

배포 키의 비밀 키(`deploy_key`)는 서브 PC 밖으로 옮기지 마세요. 이 키로는 이 저장소에만 쓸 수 있습니다.
