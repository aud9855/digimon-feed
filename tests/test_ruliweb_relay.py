"""서브 PC 루리웹 수집(collect_ruliweb.py)과 crawl.py 쪽 합치기 테스트 (네트워크 없이 실행)"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
import collect_ruliweb  # noqa: E402
import crawl  # noqa: E402

HOBBY, GAME = crawl.RELAY_SOURCES


def post(no, ts):
    link = f"https://bbs.ruliweb.com/news/board/1001/read/{no}"
    return {**crawl.make_item(title=f"[루리웹] 디지몬 {no}", link=link, source="루리웹 콘솔뉴스", badge="루리웹",
                              category=("game", "게임/공식애니")), "timestamp": int(ts)}


class CollectTest(unittest.TestCase):
    NOW = int(time.time())

    def _collect(self, previous, fns):
        with mock.patch.object(crawl, "SOURCES", list(fns.items())), \
                mock.patch.dict(crawl.PREV_SOURCES, {}, clear=True), mock.patch.dict(crawl.SOURCE_ERRORS, {}, clear=True):
            return collect_ruliweb.collect(crawl, previous, self.NOW)

    def test_only_ruliweb_and_merges_previous(self):
        old, expired, new = post(1, self.NOW - 86400), post(2, self.NOW - 15 * 86400), post(3, self.NOW)
        previous = {"sources": [{"name": GAME, "last_ok": 5, "feeds": [old, expired]}]}
        other = mock.Mock()
        out = self._collect(previous, {HOBBY: lambda: [], "다른 소스": other, GAME: lambda: [new]})
        other.assert_not_called()
        self.assertEqual([s["name"] for s in out["sources"]], [HOBBY, GAME])
        self.assertEqual([x["id"] for x in out["sources"][1]["feeds"]], [new["id"], old["id"]])

    def test_always_catches_up_to_last_ok(self):
        seen = {}

        def spy(name):
            return lambda: seen.update({name: crawl._catch_up_since()}) or []

        last_ok = self.NOW - 2 * 86400   # 오류 없이 끝난 뒤 PC 가 이틀 꺼져 있던 경우
        self._collect({"sources": [{"name": GAME, "errors": 0, "last_ok": last_ok}]}, {HOBBY: spy(HOBBY), GAME: spy(GAME)})
        self.assertEqual(seen, {HOBBY: self.NOW - collect_ruliweb.FIRST_RUN_DAYS * 86400, GAME: last_ok})

    def test_failure_keeps_posts_and_last_ok(self):
        old = post(1, self.NOW - 86400)
        out = self._collect({"sources": [{"name": GAME, "last_ok": 1234, "feeds": [old]}]},
                            {GAME: lambda: crawl.log_error("막힘") or []})
        row = out["sources"][0]
        self.assertEqual((row["errors"], row["last_ok"], len(row["feeds"])), (1, 1234, 1))


class PublishTest(unittest.TestCase):
    def test_round_trip_leaves_main_alone(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            remote, work = os.path.join(d, "remote.git"), os.path.join(d, "work")
            subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
            subprocess.run(["git", "init", "-q", work], check=True)
            git = lambda *a: collect_ruliweb.git(*a, cwd=work)  # noqa: E731
            git("remote", "add", "origin", remote)
            self.assertEqual(collect_ruliweb.fetch_previous(work), (None, {}))
            for n in (1, 2):
                parent, _ = collect_ruliweb.fetch_previous(work)
                collect_ruliweb.publish({"collected_at": n, "sources": [], "글": "한글"}, parent, work)
            _, data = collect_ruliweb.fetch_previous(work)
            self.assertEqual((data["collected_at"], data["글"]), (2, "한글"))
            branch = f"refs/heads/{collect_ruliweb.BRANCH}"
            count = subprocess.run(["git", "--git-dir", remote, "rev-list", "--count", branch], capture_output=True, text=True)
            self.assertEqual(count.stdout.strip(), "2")
            files = subprocess.run(["git", "--git-dir", remote, "ls-tree", "-r", "--name-only", branch], capture_output=True, text=True)
            self.assertEqual(files.stdout.split(), [".github/workflows/start-scrape.yml", collect_ruliweb.DATA_NAME])
            self.assertEqual(git("ls-remote", "--heads", "origin").split()[1:], [branch])

    def test_posts_are_uploaded_even_if_workflow_is_rejected(self):
        trees = []

        def fake_git(*args, stdin=None, cwd=None):
            if args[0] == "mktree":
                trees.append(stdin)
            if args[0] == "push" and ".github" in trees[-1]:
                raise RuntimeError("refusing to allow a deploy key to create or update workflow")
            return "0" * 40

        with mock.patch.object(collect_ruliweb, "git", fake_git):
            collect_ruliweb.publish({"collected_at": 1, "sources": []}, None)
        self.assertEqual(trees[-1].split("\t")[1:], [collect_ruliweb.DATA_NAME + "\n"])

    def test_start_workflow(self):
        """올리는 브랜치에서만 돌고, 실제로 있는 워크플로를 시작하는지"""
        import yaml
        with open(collect_ruliweb.START_FILE, encoding="utf-8") as f:
            text = f.read()
        wf = yaml.safe_load(text)
        self.assertEqual(wf[True]["push"]["branches"], [collect_ruliweb.BRANCH])   # yaml 은 on 을 True 로 읽음
        self.assertEqual(wf["permissions"], {"actions": "write"})
        self.assertIn("gh workflow run scrape.yml", text)
        self.assertTrue(os.path.exists(os.path.join(ROOT, ".github", "workflows", "scrape.yml")))

    def test_unreachable_remote_is_an_error(self):
        """접속 실패를 '브랜치 없음'으로 보고 새로 시작하면 받아 둔 글을 잃음"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            collect_ruliweb.git("remote", "add", "origin", os.path.join(d, "없음.git"), cwd=d)
            with self.assertRaises(RuntimeError):
                collect_ruliweb.fetch_previous(d)


class RelayTest(unittest.TestCase):
    def _run(self, data):
        direct = mock.Mock(return_value=[])
        sources = [("다른 소스", lambda: [{"id": "x"}]), (HOBBY, direct), (GAME, direct)]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "relay.json")
            if data is not None:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(data if isinstance(data, str) else json.dumps(data))
            with mock.patch.object(crawl, "RELAY_FILE", path):
                items, status = crawl.crawl_all(crawl.with_relay(sources), workers=2)
        return items, {s["name"]: s for s in status}, direct.call_count

    def test_direct_crawl_without_usable_file(self):
        for data in (None, "", "{깨짐", {}, {"collected_at": 1}):
            self.assertEqual(self._run(data)[2], 2, data)

    def test_uses_posts_from_sub_pc(self):
        now = int(time.time())
        bad = [{"id": "y"}, {**post(9, now), "link": "https://example.com/1"}, "글자"]
        items, status, direct = self._run({"collected_at": now, "sources": [
            {"name": HOBBY, "errors": 0, "feeds": []}, {"name": GAME, "errors": 0, "feeds": [post(1, now), *bad]}]})
        self.assertEqual(direct, 0)
        self.assertEqual([x["id"] for x in items], ["x", post(1, now)["id"]])
        self.assertEqual((status[GAME]["count"], status[GAME]["errors"]), (1, 0))

    def test_stale_or_failed_is_reported_but_posts_are_kept(self):
        now = int(time.time())
        for at, errors, word in ((now - 13 * 3600, 0, "13시간째"), (now, 1, "막힘")):
            _, status, _ = self._run({"collected_at": at, "sources": [
                {"name": GAME, "errors": errors, "last_error": "막힘", "feeds": [post(1, now)]}]})
            self.assertEqual((status[GAME]["count"], status[GAME]["errors"]), (1, 1))
            self.assertIn(word, status[GAME]["last_error"])


if __name__ == "__main__":
    unittest.main()
