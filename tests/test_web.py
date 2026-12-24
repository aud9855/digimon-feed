"""웹 화면(public/index.html) 테스트. 화면 함수는 node 로 실행 (node 가 없으면 그 시험만 건너뜀)

실행: python -m unittest discover -s tests
"""
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
import build_dex  # noqa: E402
import crawl  # noqa: E402

with open(os.path.join(ROOT, "public", "index.html"), encoding="utf-8") as f:
    HTML = f.read()


def _between(start, end):
    return HTML[HTML.index(start):HTML.index(end)]


def run_js(expression):
    """index.html 의 화면 함수만 떼어 node 로 실행하고 결과를 돌려줌"""
    script = "\n".join([
        _between("    function escapeHtml(", "    // Theme Management").replace("location.href", "'https://feed.test/'"),
        _between("    // Title Cleaner", "    // Bookmarks (스크랩)"),
        _between("    function upcomingReleases(", "    function toggleReleases("),
        _between("    // Dex Order", "    // End Dex Order"),
        _between("    // Source Status", "    // End Source Status"),
        f"console.log(JSON.stringify({expression}));",
    ])
    out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


class FilesTest(unittest.TestCase):
    def test_docs_is_copy_of_public(self):
        for name in ("index.html", "sw.js"):
            self.assertTrue(filecmp.cmp(os.path.join(ROOT, "public", name), os.path.join(ROOT, "docs", name), shallow=False), name)

    def test_evo_files_are_copied(self):
        a, b = (os.path.join(ROOT, d, "data", "evo") for d in ("public", "docs"))
        names = sorted(os.listdir(a))
        self.assertEqual(names, sorted(os.listdir(b)))
        self.assertEqual(filecmp.cmpfiles(a, b, names, shallow=False)[0], names)

    def test_title_prefixes_match_crawler(self):
        listed = re.search(r"replace\(/\^\\\[\((.*?)\)\\\]", HTML).group(1).split("|")
        self.assertEqual(set(crawl.SOURCE_PREFIXES) - set(listed), set())


@unittest.skipUnless(shutil.which("node"), "node 가 없음")
class ScreenTest(unittest.TestCase):
    def test_clean_title(self):
        cases = {
            "[일본뉴스] 디지몬 소식": "디지몬 소식",
            "[하비뉴스] 【한정 판매】 오메가몬": "【한정 판매】 오메가몬",
            "[일본뉴스] 【디지몬 카드 개봉 #01】": "【디지몬 카드 개봉 #01】",
            "[현장] 홍대에 떴다": "[현장] 홍대에 떴다",
        }
        self.assertEqual(run_js(f"{json.dumps(list(cases))}.map(cleanTitle)"), list(cases.values()))

    def test_clean_snippet(self):
        news = "https://news.google.com/rss/articles/x"
        item = lambda title, snippet, link="https://a.test/", **kw: dict(title=title, snippet=snippet, link=link, **kw)
        cases = [
            # 숨김: 제목 + 언론사, 원제 + 언론사, 고정 문구, 내용 없는 글
            (item("[뉴스] 디지몬 신작", "디지몬 신작 게임메카", news), ""),
            (item("[일본뉴스] 번역", "デジモン新作 4Gamer.net", news, title_orig="デジモン新作"), ""),
            (item("[인스타] 글", "인스타그램 디지몬 관련 공개 게시물입니다."), ""),
            (item("[위키몬 신규] 유카", "Wikimon에 새로 등록된 공식 신규 문서 (Yuka)입니다."), ""),
            (item("[해외공식] 글", "\u200b \u200b ... Read more"), ""),
            (item("글", None), ""),
            # 보임: 발매일·가격, 본문, 제목으로 시작하지만 내용이 더 있는 글
            (item("[공식 상품] 디지바이스", "발매 2026-12-19 · 4,378엔"), "발매 2026-12-19 · 4,378엔"),
            (item("[해외공식] 글", "\u200b A new figure... Read more"), "A new figure…"),
            (item("디지몬", "디지몬 새 소식을 전합니다"), "디지몬 새 소식을 전합니다"),
        ]
        self.assertEqual(run_js(f"{json.dumps([c[0] for c in cases])}.map(cleanSnippet)"), [c[1] for c in cases])

    def test_tabs(self):
        items = [
            dict(id="a", source_badge="루리웹", category="figure"),
            dict(id="b", source_badge="일본뉴스", category="figure"),           # 뉴스에서 온 굿즈 글도 굿즈 탭에
            dict(id="c", source_badge="일본뉴스", category="figure", group="b"),  # 같은 소식 → 한 장
            dict(id="d", source_badge="디지카", category="card"),
            dict(id="e", source_badge="해외뉴스", category="game"),
        ]
        tabs = ["all", "site_figure", "site_card", "site_game", "site_news", "site_community"]
        self.assertEqual(run_js(f"tabCounts({json.dumps(items)}, {json.dumps(tabs)})"),
                         {"all": 4, "site_figure": 2, "site_card": 1, "site_game": 1, "site_news": 2, "site_community": 0})
        # 스크랩 보기는 묶지 않으므로 숫자도 글 수 그대로
        self.assertEqual(run_js(f"tabCounts({json.dumps(items)}, ['all', 'site_figure'], false)"),
                         {"all": 5, "site_figure": 3})

    def test_every_chip_has_a_tab_rule(self):
        chips = re.findall(r"data-cat=\"([a-z_]+)\"", HTML)
        self.assertIn("site_figure", chips)
        self.assertNotIn("site_hobby", chips)
        for tab in chips:
            self.assertIn(f"case '{tab}':", HTML, tab)

    def test_missing_image_has_no_url(self):
        self.assertEqual(run_js("[null, '', 'javascript:alert(1)', 'https://a.test/x.png'].map(safeUrl)"),
                         ["", "", "", "https://a.test/x.png"])

    def test_upcoming_releases(self):
        item = lambda title, first, last=None, **kw: dict(title=title, release_date=first, release_until=last or first, **kw)
        feeds = [  # 화면의 feeds 처럼 최신순
            item("[공식 상품] 연기됨", "2027-03-01", "2027-03-31"),
            item("연기됨", "2026-12-01", "2026-12-31"),   # 같은 상품의 옛 기록
            item("[공식 상품] 앞당겨짐", "2026-12-10"),
            item("앞당겨짐", "2026-12-25"),
            item("12월", "2026-12-01", "2026-12-31"),
            item("내일", "2026-12-16"),
            item("오늘", "2026-12-15"),
            item("어제", "2026-12-14"),
            {"title": "발매일 없는 옛 데이터"},
        ]
        got = run_js(f"upcomingReleases({json.dumps(feeds)}, '2026-12-15').map(x => [cleanTitle(x.title), releaseBadge(x, '2026-12-15')])")
        self.assertEqual(got, [["오늘", "오늘"], ["내일", "D-1"], ["12월", "12월"], ["연기됨", "27년 3월"]])

    def test_group_cards(self):
        item = lambda id_, ts, group=None: dict(id=id_, timestamp=ts, **({"group": group} if group else {}))
        shape = "groupCards(%s).map(g => [g.lead.id, g.others.map(x => x.id)])"
        feeds = [item("d", 50), item("c", 40, "a"), item("b", 30, "a"), item("x", 25), item("a", 20, "a"), item("y", 10)]
        self.assertEqual(run_js(shape % json.dumps(feeds)), [["d", []], ["x", []], ["a", ["c", "b"]], ["y", []]])
        # 대표가 기간·검색에서 빠지면 먼저 올라온 글이 대신하고, 한 건만 남으면 보통 카드
        self.assertEqual(run_js(shape % json.dumps(feeds[:3])), [["d", []], ["b", ["c"]]])
        self.assertEqual(run_js(shape % json.dumps(feeds[:2])), [["d", []], ["c", []]])

    def test_new_items(self):
        item = lambda id_, fs=None, group=None: dict(id=id_, timestamp=100, **({"first_seen": fs} if fs else {}),
                                                    **({"group": group} if group else {}))
        feeds = [item("old"), item("seen", 50), item("fresh", 200), item("lead", 50, "lead"), item("folded", 300, "lead")]
        shape = "groupCards(%s).map(g => [g.lead.id, isNewCard(g, %d)])"
        # 첫 방문(기준 0)에는 새 글 없음
        self.assertEqual(run_js(shape % (json.dumps(feeds), 0)), [["old", False], ["seen", False], ["fresh", False], ["lead", False]])
        # 기준 100: first_seen 이 더 큰 글, 접힌 글만 새 글인 묶음도 새 카드. first_seen 없는 옛 글은 아님
        self.assertEqual(run_js(shape % (json.dumps(feeds), 100)), [["old", False], ["seen", False], ["fresh", True], ["lead", True]])

    def test_seen_mark(self):
        feeds = json.dumps([{"first_seen": 300}, {"first_seen": 200}, {}])
        # 첫 방문: 기준 0, 다음을 위해 가장 늦은 first_seen 저장
        self.assertEqual(run_js(f"nextSeenMark(0, null, {feeds})"), {"since": 0, "save": 300})
        # 다음 방문: 지난번 값이 기준
        self.assertEqual(run_js(f"nextSeenMark(250, null, {feeds})"), {"since": 250, "save": 300})
        # 같은 탭에서 새로고침: 처음 정한 기준 유지(첫 방문의 0도 유지)
        self.assertEqual(run_js(f"nextSeenMark(300, 250, {feeds})"), {"since": 250, "save": 300})
        self.assertEqual(run_js(f"nextSeenMark(300, 0, {feeds})"), {"since": 0, "save": 300})
        # first_seen 이 없는 옛 데이터: 저장값이 줄지 않음
        self.assertEqual(run_js("nextSeenMark(250, null, [{}])"), {"since": 250, "save": 250})

    def test_feed_age(self):
        now = "Date.UTC(2026, 11, 22, 3, 0, 0)"  # 2026-12-22 12:00 KST
        self.assertEqual(run_js(f"feedAgeHours('2026-12-22 10:06:03', {now})"), 1.8991666666666667)
        self.assertEqual(run_js(f"feedAgeHours('2026-12-21 23:30:00', {now})"), 12.5)
        self.assertEqual(run_js(f"feedAgeHours('2026-12-22T12:30', {now})"), 0)  # 시계가 조금 어긋나도 음수 없음
        self.assertEqual(run_js(f"['', null, '방금 전', '2026-12-22 10:06:03Z', '2026-12-22T10:06:03+09:00'].map(v => feedAgeHours(v, {now}))"),
                         [None, None, None, None, None])  # 시간대가 붙은 문자열은 한국 시각으로 잘못 읽지 않음
        self.assertEqual(run_js("STALE_HOURS"), 12)

    def test_source_summary(self):
        sources = [
            {"name": "A", "count": 30, "errors": 0, "seconds": 1.2},
            {"name": "B", "count": 0, "errors": 2, "seconds": 3.0, "last_error": "HTTP 403"},
            {"name": "C", "count": 5, "errors": 1, "seconds": 0.4, "last_error": "timeout"},
        ]
        got = run_js(f"summarizeSources({json.dumps(sources)})")
        self.assertEqual([r["name"] for r in got["rows"]], ["A", "B", "C"])  # 순서는 JSON 그대로
        self.assertEqual([r["count"] for r in got["rows"]], [30, 0, 5])
        self.assertEqual(got["rows"][1]["lastError"], "HTTP 403")
        self.assertEqual((got["total"], got["empty"], got["failed"]), (35, 1, 2))
        # sources 가 없는 옛 데이터
        for empty in ("null", "undefined", "{}", "[null, {}]"):
            self.assertEqual(run_js(f"summarizeSources({empty})"), {"rows": [], "total": 0, "empty": 0, "failed": 0})

    def test_source_summary_matches_feed_file(self):
        with open(os.path.join(ROOT, "public", "digimon_feeds.json"), encoding="utf-8") as f:
            sources = json.load(f).get("sources") or []
        self.assertTrue(sources, "피드 파일에 sources 가 없음")
        got = run_js(f"summarizeSources({json.dumps(sources)})")
        self.assertEqual([(r["name"], r["count"], r["errors"]) for r in got["rows"]],
                         [(s["name"], s["count"], s["errors"]) for s in sources])

    def test_dex_order(self):
        dex = [{"no": "0001", "official": True}, {"no": "0002", "official": True}, {"no": "1332", "official": True},
               {"no": "EX-0001", "official": False}, {"no": "EX-0002", "official": False}]
        nos = lambda expr: run_js(f"({expr}).map(d => d.no)")
        data = json.dumps(dex)
        self.assertEqual(nos(f"sortDex({data}, 'no')"), [d["no"] for d in dex])
        self.assertEqual(nos(f"sortDex({data}, 'new')"), ["1332", "0002", "0001", "EX-0001", "EX-0002"])
        self.assertEqual(nos(f"newestDex({data}, 2)"), ["1332", "0002"])

    def test_evo_slot_matches_builder(self):
        with open(os.path.join(ROOT, "public", "data", "dex.json"), encoding="utf-8") as f:
            dex = [{k: d[k] for k in ("no", "api_id") if k in d} for d in json.load(f)["digimons"]]
        self.assertEqual(run_js(f"{json.dumps(dex)}.map(evoSlot)"), [list(build_dex.evo_slot(d)) for d in dex])

    def test_wikimon_link(self):
        cases = [
            ({"api_name": "Hackmon"}, None, "Huckmon"),
            ({"api_name": "Omegamon(Merciful Mode)"}, {}, "Omegamon:_Merciful_Mode"),
            ({"name_en": "ZOMBIEPLUTOMON"}, {"wiki": "Zombie Plutomon"}, "Zombie_Plutomon"),
            ({"name_en": "YUKINAMON"}, None, "Yukinamon"),
            ({}, None, ""),
        ]
        self.assertEqual(run_js(f"{json.dumps([c[:2] for c in cases])}.map(([d, e]) => wikimonPageName(d, e))"), [c[2] for c in cases])


if __name__ == "__main__":
    unittest.main()
