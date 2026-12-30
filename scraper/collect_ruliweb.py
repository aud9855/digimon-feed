"""집에 있는 PC(서브 PC)에서 루리웹만 수집해 ruliweb-data 브랜치에 올림

GitHub Actions 서버에서는 루리웹 접속이 시간 초과로 실패해(2026-12-26~) 수집만 따로 돌린다.
올리면 피드 수집(scrape.yml)이 바로 시작되고, crawl.py 가 그 결과를 읽어 합친다. 설치 방법은 sub-pc/README.md

실행: python scraper/collect_ruliweb.py             수집해서 올림
      python scraper/collect_ruliweb.py --dry-run   수집만 하고 올리지 않음
      --update   먼저 코드를 origin/main 으로 맞춤 (이 폴더의 수정 내용은 사라짐 → 설치 폴더에서만)
      --log 파일 출력을 파일에 덧붙임 (예약 작업용)
"""
import argparse
import json
import os
import subprocess
import sys
import time
import traceback

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BRANCH = "ruliweb-data"
DATA_NAME = "ruliweb.json"
START_FILE = os.path.join(ROOT, "scraper", "start_scrape.yml")   # 올릴 때마다 피드 수집을 시작하는 설정
KEEP_DAYS = 14          # GitHub 쪽 수집이 며칠 멈춰도 글이 빠지지 않도록 올려 두는 기간
FIRST_RUN_DAYS = 10     # 처음 실행할 때 거슬러 받을 기간 (게시판마다 최대 장 수까지만)
LOG_MAX = 1_000_000
BOT = {"GIT_AUTHOR_NAME": "DigiBot", "GIT_AUTHOR_EMAIL": "digibot@users.noreply.github.com",
       "GIT_COMMITTER_NAME": "DigiBot", "GIT_COMMITTER_EMAIL": "digibot@users.noreply.github.com"}


def git(*args, stdin=None, cwd=None) -> str:
    """git 실행 → 출력. 실패하면 예외 (창 없이 돌므로 암호를 묻지 않고 바로 실패하게 함)"""
    res = subprocess.run(["git", *args], cwd=cwd or ROOT, capture_output=True, timeout=300,
                         input=None if stdin is None else stdin.encode("utf-8"),   # 글자 모드는 Windows 에서 줄바꿈을 바꿈
                         env={**os.environ, **BOT, "GIT_TERMINAL_PROMPT": "0"},
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if res.returncode:
        raise RuntimeError(f"git {args[0]} 실패: {(res.stderr or res.stdout).decode('utf-8', 'replace').strip()[:500]}")
    return res.stdout.decode("utf-8", "replace").strip()


def fetch_previous(cwd=None):
    """이미 올린 결과 → (커밋, 내용). 브랜치가 없으면 (None, {}). 접속 실패는 예외로 올림"""
    if not git("ls-remote", "--heads", "origin", f"refs/heads/{BRANCH}", cwd=cwd):
        return None, {}
    git("fetch", "--quiet", "--depth=1", "origin", BRANCH, cwd=cwd)
    commit = git("rev-parse", "FETCH_HEAD", cwd=cwd)
    try:
        data = json.loads(git("show", f"{commit}:{DATA_NAME}", cwd=cwd))
    except (RuntimeError, ValueError) as e:
        print(f"[Warning] 전에 올린 결과를 읽지 못해 새로 만듦: {e}")
        data = {}
    return commit, data if isinstance(data, dict) else {}


def collect(crawl, previous: dict, now: int) -> dict:
    """루리웹 소스를 수집하고 전에 올린 글과 합침"""
    rows = {r["name"]: r for r in previous.get("sources") or [] if isinstance(r, dict) and r.get("name")}
    sources = [(name, fn) for name, fn in crawl.SOURCES if name in crawl.RELAY_SOURCES]
    # PC 가 꺼져 있던 동안의 글도 받도록, 직전 성공 여부와 상관없이 늘 마지막 성공 시각까지 거슬러 받음
    crawl.PREV_SOURCES.clear()
    for name, _ in sources:
        last_ok = rows.get(name, {}).get("last_ok") or now - FIRST_RUN_DAYS * 86400
        crawl.PREV_SOURCES[name] = {"errors": 1, "last_ok": last_ok}

    out = []
    for name, fn in sources:   # 같은 사이트라 차례대로
        items, status = crawl._run_source(name, fn)
        feeds = {x["id"]: x for x in rows.get(name, {}).get("feeds") or []}
        feeds.update((x["id"], x) for x in items)
        kept = [x for x in feeds.values() if x.get("timestamp", 0) >= now - KEEP_DAYS * 86400]
        kept.sort(key=lambda x: (-x["timestamp"], x["id"]))
        print(f"  {name}: 이번에 {len(items)}건, 오류 {status['errors']}회 → 올릴 글 {len(kept)}건")
        out.append({**status, "feeds": kept})
    return {"collected_at": now, "sources": out}


def publish(payload: dict, parent, cwd=None):
    """결과 파일과 수집 시작 설정만 든 커밋을 만들어 올림. 작업 폴더와 main 은 건드리지 않음"""
    def tree(*entries):
        return git("mktree", stdin="".join(f"{e}\n" for e in entries), cwd=cwd)

    def push(*entries):
        commit = git("commit-tree", tree(*entries), *(["-p", parent] if parent else []),
                     "-m", "chore(ruliweb): 루리웹 수집 결과", cwd=cwd)
        git("push", "--quiet", "origin", f"{commit}:refs/heads/{BRANCH}", cwd=cwd)

    blob = git("hash-object", "-w", "--stdin", stdin=json.dumps(payload, ensure_ascii=False, indent=1), cwd=cwd)
    data = f"100644 blob {blob}\t{DATA_NAME}"
    try:
        with open(START_FILE, encoding="utf-8") as f:
            start = git("hash-object", "-w", "--stdin", stdin=f.read(), cwd=cwd)
        workflows = tree(f"100644 blob {start}\tstart-scrape.yml")
        push(f"040000 tree {tree(f'040000 tree {workflows}{chr(9)}workflows')}\t.github", data)
    except (OSError, RuntimeError) as e:   # 설정 파일이 거부돼도 글은 올림 (수집은 GitHub 예약으로)
        print(f"[Warning] 수집 시작 설정을 함께 올리지 못해 글만 올림: {e}")
        push(data)


def run(args) -> int:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] 루리웹 수집 시작")
    if args.update:
        git("fetch", "--quiet", "--depth=1", "origin", "main")
        git("reset", "--quiet", "--hard", "FETCH_HEAD")
    sys.path.insert(0, os.path.join(ROOT, "scraper"))
    import crawl   # 코드를 맞춘 뒤에 읽음

    parent, previous = fetch_previous()
    payload = collect(crawl, previous, int(time.time()))
    if args.dry_run:
        print("올리지 않고 끝냄 (--dry-run)")
    else:
        publish(payload, parent)
        print("올리기 완료")
    return 1 if all(s["errors"] for s in payload["sources"]) else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--log")
    args = ap.parse_args()
    if args.log:   # pythonw 로 돌 때는 화면 출력이 없음
        mode = "w" if os.path.exists(args.log) and os.path.getsize(args.log) > LOG_MAX else "a"
        sys.stdout = sys.stderr = open(args.log, mode, encoding="utf-8", buffering=1)
    try:
        return run(args)
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
