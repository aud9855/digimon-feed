"""crawl.py 오프라인 테스트 (네트워크 없이 실행)

실행: python -m unittest discover -s tests
"""
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
import crawl  # noqa: E402


class ParseDateTest(unittest.TestCase):
    def test_rfc2822(self):
        self.assertEqual(crawl.parse_date("Sun, 11 Oct 2026 16:54:48 GMT"),
                         int(datetime(2026, 10, 11, 16, 54, 48, tzinfo=crawl.timezone.utc).timestamp()))

    def test_date_only_is_kst_midnight(self):
        expected = int(datetime(2026, 10, 14, tzinfo=crawl.KST).timestamp())
        for s in ("2026-10-14", "2026.10.14", "2026/10/14", "26.10.14"):
            self.assertEqual(crawl.parse_date(s), expected, s)

    def test_invalid(self):
        self.assertIsNone(crawl.parse_date(""))
        self.assertIsNone(crawl.parse_date("2026-13-40"))
        self.assertIsNone(crawl.parse_date("어제"))


class ClassifyTest(unittest.TestCase):
    def test_short_keyword_word_boundary(self):
        # 'ost' 가 'ghost' 안에서 걸리면 안 됨
        self.assertNotEqual(crawl.classify_category("Digimon Ghost Game episode")[0], "sns")

    def test_set_code(self):
        self.assertEqual(crawl.classify_category("BT18 박스 개봉")[0], "card")
        self.assertNotEqual(crawl.classify_category("next week")[0], "card")

    def test_new_project_trigger(self):
        self.assertEqual(crawl.classify_category("디지몬 신작 애니 제작 결정"), ("game", "신작/공식속보"))

    def test_keywords(self):
        # (제목, 출처 뱃지, 기대 분류) — 해외 뉴스는 번역된 한국어 제목으로도 분류
        cases = [
            ("「디지몬 어드벤처」 메지루시 액세서리 제3탄", "일본뉴스", "figure"),
            ("디지몬 도트 피규어 참 제2탄", "일본뉴스", "figure"),
            ("デジモン ぬいぐるみ 登場", "일본뉴스", "figure"),
            ("디지몬과 다마고치 30주년 기념 세트 2차 예약", "일본뉴스", "figure"),
            ("디지몬 교통카드 출시", "인스타그램", "figure"),
            ("디지몬 알리시온 사전 등록 개시", "해외뉴스", "card"),
            ("그레이프 메모리 부스트!! [LM-038](스타트 덱)", "해외뉴스", "card"),
            ("디지몬 스토리 타임 스트레인저 DLC 트레일러 공개", "해외뉴스", "game"),
            ("TV 애니메이션 디지몬 아오노아카시 방송 시작", "일본뉴스", "game"),
            ("【デジモンUP】ヴァンデモンの評価と性能", "일본뉴스", "game"),
            ("디지바이스 사용법 공략", "뉴스", "game"),
            ("디지몬 슈퍼럼블 신규 지역 추가", "뉴스", "game"),
            ("Digimon anime episode 12 review", "해외뉴스", "game"),
            ("디지몬 스토리 발매일 확정", "뉴스", "game"),   # '발매'만으로 굿즈가 되지 않음
            ("디지몬 카드 게임 신규 부스터 예약", "디지카", "card"),
            ("Snow Man 사쿠마 다이스케 캐리커처", "일본뉴스", "general"),
            # 검토에서 찾은 것
            ("디지몬 어드벤처 아구몬 소프비 예약 개시", "일본뉴스", "figure"),       # 작품 이름보다 예약이 먼저
            ("「デジモン」新作一番くじ登場", "일본뉴스", "figure"),                # 신작 + 굿즈
            ("デジモンアドベンチャー POP UP SHOP in 東京", "일본뉴스", "figure"),
            ("포켓몬: 와일드 카드 열기 속 2027년 디지몬 애니메이션", "해외뉴스", "game"),
            ("덱스도르가몬 등장", "뉴스", "general"),
            ("디지몬 알리시온 라이브 방송 일정", "해외뉴스", "card"),
            ("디지몬 프론티어 에피소드 재방송", "일본뉴스", "game"),
            ("デジモンアドベンチャー Blu-ray BOX 発売", "일본뉴스", "game"),
        ]
        for title, badge, want in cases:
            self.assertEqual(crawl.classify_category(title, "general", badge)[0], want, title)

    def test_reclassify_uses_translated_title(self):
        item = {"title": "[일본뉴스] TV 애니메이션 「디지몬 세이버즈」 방영 20주년",
                "title_orig": "TVアニメ「デジモンセイバーズ」放送20周年", "source": "x", "source_badge": "일본뉴스",
                "category": "general"}
        crawl.reclassify(item)
        self.assertEqual(item["category"], "game")
        # 낱말이 없으면 뉴스는 지난 분류가 아니라 '일반'으로 (옛 규칙의 오분류가 남지 않게)
        item = {"title": "[일본뉴스] 사쿠마 캐리커처", "source_badge": "일본뉴스", "category": "figure"}
        crawl.reclassify(item)
        self.assertEqual(item["category"], "general")

    def test_reclassify_keeps_fixed_and_official_default(self):
        fixed = {"title": "디지몬 게임 소식", "source": "AmiAmi", "source_badge": "하비뉴스", "category": "figure"}
        crawl.reclassify(fixed)
        self.assertEqual(fixed["category"], "figure")
        official = {"title": "[공식] 디지몬 도감에 새로 추가", "source": "digimon.net", "source_badge": "디지몬웹",
                    "category": "general"}
        crawl.reclassify(official)
        self.assertEqual(official["category"], "game")   # 공식 글의 기본 분류는 '게임'


class SpamTest(unittest.TestCase):
    def test_gambling(self):
        self.assertTrue(crawl.is_spam({"title": "디지몬 카지노 이벤트", "link": "https://x.test/"}))

    def test_wikimon_betamon_is_not_spam(self):
        self.assertFalse(crawl.is_spam({"title": "[위키몬 신규] Betamon", "source": "Wikimon",
                                        "link": "https://wikimon.net/Betamon", "source_badge": "위키몬"}))

    def test_untrusted_news_source(self):
        self.assertTrue(crawl.is_spam({"title": "디지몬", "source": "아무블로그", "source_badge": "뉴스",
                                       "link": "https://news.google.com/x"}))


class MakeItemTest(unittest.TestCase):
    def test_shape(self):
        item = crawl.make_item(title="t", link="https://a.test/1", source="s", badge="b",
                               category=("card", "카드게임(TCG)"), raw_date="2026-10-14")
        self.assertEqual(list(item), ["id", "title", "snippet", "source", "source_badge", "category",
                                      "category_name", "link", "image", "timestamp", "created_at"])
        self.assertEqual(item["id"], crawl.get_hash_id("https://a.test/1"))
        self.assertEqual(item["created_at"], "2026-10-14 00:00")

    def test_id_key_and_unknown_date(self):
        item = crawl.make_item(title="t", link="https://a.test/", id_key="k", source="s", badge="b",
                               category=("general", "일반/뉴스"))
        self.assertEqual(item["id"], crawl.get_hash_id("k"))
        self.assertTrue(item["keep_first_seen"])


class SourcesTest(unittest.TestCase):
    def test_registry(self):
        names = [n for n, _ in crawl.SOURCES]
        self.assertEqual(len(names), len(set(names)), "소스 이름이 겹침")
        for name, fn in crawl.SOURCES:
            self.assertTrue(callable(fn), name)

    def test_paused_sources_are_skipped(self):
        names = [n for n, _ in crawl.SOURCES]
        active = [n for n, _ in crawl.ACTIVE_SOURCES]
        self.assertEqual(set(crawl.PAUSED_SOURCES) - set(names), set(), "끈 소스 이름이 SOURCES에 없음 (오타)")
        self.assertEqual(set(active) & set(crawl.PAUSED_SOURCES), set())
        self.assertEqual(len(active) + len(crawl.PAUSED_SOURCES), len(names))
        self.assertEqual(active, [n for n in names if n in active], "켜 둔 소스의 순서가 바뀜")
        for reason in crawl.PAUSED_SOURCES.values():
            self.assertTrue(reason.strip())

    def test_crawl_all_uses_active_sources_by_default(self):
        called = []
        fake = [("켜짐", lambda: called.append("켜짐") or [{"id": "1"}])]
        with mock.patch.object(crawl, "ACTIVE_SOURCES", fake):
            items, statuses = crawl.crawl_all(workers=1)
        self.assertEqual(called, ["켜짐"])
        self.assertEqual([s["name"] for s in statuses], ["켜짐"])

    def test_crawl_all_isolates_failures_and_keeps_order(self):
        def ok():
            return [{"id": "1"}, {"id": "2"}]

        def logs_error():
            crawl.log_error("HTTP 403")
            return []

        def crashes():
            raise RuntimeError("boom")

        items, status = crawl.crawl_all([("ok", ok), ("err", logs_error), ("crash", crashes), ("ok2", ok)], workers=3)
        self.assertEqual([x["id"] for x in items], ["1", "2", "1", "2"])
        by = {s["name"]: s for s in status}
        self.assertEqual([s["name"] for s in status], ["ok", "err", "crash", "ok2"])
        self.assertEqual((by["ok"]["count"], by["ok"]["errors"]), (2, 0))
        self.assertEqual((by["err"]["count"], by["err"]["errors"]), (0, 1))
        self.assertIn("403", by["err"]["last_error"])
        self.assertEqual(by["crash"]["errors"], 1)


class ReleaseTest(unittest.TestCase):
    """공식 상품의 발매일 → 다가오는 발매"""
    NOW = int(datetime(2026, 12, 15, 18, tzinfo=crawl.KST).timestamp())

    def _card(self, title, release, link="detail.php?item_type=0&jan_cd=1", price="300円(税込)"):
        return (f'<li class="c-cardList c-card"><a href="{link}"><p class="c-card__tit">{title}</p>'
                f'<dl><dt>発売日 : </dt><dd>{release}</dd><dt>価 格 : </dt><dd>{price}</dd></dl></a></li>')

    def _crawl(self, pages):
        """네트워크와 시각을 바꿔치기해 crawl_official_products 실행. pages = {"goods": html}"""
        def fake_get(url, **_kw):
            path = url.rstrip("/").rsplit("/", 1)[1]
            return mock.Mock(text=pages.get(path, ""), raise_for_status=lambda: None)
        with mock.patch.object(crawl, "http_get", fake_get), mock.patch.object(crawl.time, "time", lambda: self.NOW):
            return crawl.crawl_official_products()

    def test_parse_release(self):
        cases = {
            "2026年12月19日発売": ("발매 2026-12-19", "2026-12-19", "2026-12-19"),
            "2017年12月14日～": ("발매 2017-12-14", "2017-12-14", "2017-12-14"),
            "2026年12月上旬発売予定": ("발매 2026년 12월 초순", "2026-12-01", "2026-12-10"),
            "2026年12月中旬発売": ("발매 2026년 12월 중순", "2026-12-11", "2026-12-20"),
            "2028年02月下旬発売予定": ("발매 2028년 2월 하순", "2028-02-21", "2028-02-29"),
            "2026年12月発送予定": ("발송 2026년 12월", "2026-12-01", "2026-12-31"),
            "2026/12/19発売": ("발매 2026-12-19", "2026-12-19", "2026-12-19"),
            "第1弾 2026年12月19日発売": ("발매 2026-12-19", "2026-12-19", "2026-12-19"),
            "발매 2026-12-19": ("발매 2026-12-19", "2026-12-19", "2026-12-19"),
        }
        for raw, expected in cases.items():
            r = crawl.parse_release(raw)
            self.assertEqual((r["text"], r["release_date"], r["release_until"]), expected, raw)
        for raw in ("", None, "未定", "2026年13月発売", "2026年02月30日発売", "300円(税込)"):
            self.assertIsNone(crawl.parse_release(raw), raw)

    def test_ko_price(self):
        cases = {
            "4,378円(税込)": "4,378엔(세금 포함)",
            "990円（税込）": "990엔(세금 포함)",
            "9,680円(税込": "9,680엔(세금 포함)",
            "4,500円（税込み）": "4,500엔(세금 포함)",
            "6,270円（税込）～": "6,270엔(세금 포함)부터",
            "各1,045円(税込)": "각 1,045엔(세금 포함)",
            "1,000円～2,000円": "1,000엔~2,000엔",
            "3,000円(税別)〜": "3,000엔(세금 별도)부터",
            "8800": "8,800엔",
            "パック：￥220(税込)／自販機：￥200(税込)": "팩:220엔(세금 포함)/자판기:200엔(세금 포함)",
            "パッケージ通常版 7,200円（税抜き）他各種アリ": "패키지 일반판 7,200엔(세금 별도) 외 여러 종",
            "": "",
        }
        for raw, ko in cases.items():
            self.assertEqual(crawl.ko_price(raw), ko)
            self.assertEqual(crawl.ko_price(ko), ko, "두 번 바꿔도 같아야 함")

    def test_products_after_eighth_only_when_upcoming(self):
        past = [self._card(f"지난 상품{n}", "2026年11月01日発売", f"detail.php?jan_cd={n}") for n in range(8)]
        late = [self._card("어제", "2026年12月14日発売", "detail.php?jan_cd=20"),
                self._card("오늘", "2026年12月15日発売", "detail.php?jan_cd=21"),
                self._card("지난 초순", "2026年12月上旬発売", "detail.php?jan_cd=22"),
                self._card("이번 중순", "2026年12月中旬発売", "detail.php?jan_cd=23"),
                self._card("미정", "未定", "detail.php?jan_cd=24")]
        items = self._crawl({"goods": "".join(past + late)})
        self.assertEqual([x["title"] for x in items[8:]], ["[공식 상품] 오늘", "[공식 상품] 이번 중순"])
        self.assertEqual((items[9]["release_date"], items[9]["release_until"]), ("2026-12-11", "2026-12-20"))

    def test_product_id_and_timestamp(self):
        items = self._crawl({"goods": self._card("상품", "2026年12月19日発売") + self._card("옛 상품", "2026年03月中旬発売")
                             + self._card("미정", "未定")})
        # id 가 바뀌면 사용자의 스크랩이 끊김
        self.assertEqual(items[0]["id"], crawl.get_hash_id(
            "https://digimon.net/product/goods/detail.php?item_type=0&jan_cd=1_상품"))
        self.assertEqual(items[0]["timestamp"], self.NOW)
        self.assertEqual(items[1]["created_at"], "2026-03-20 00:00")  # 지난 상품이 새 글로 올라오지 않음
        self.assertNotIn("release_until", items[2])

    def test_old_items_get_release_fields(self):
        def old(snippet, title="[공식 상품] 디지바이스"):
            return {"id": snippet, "title": title, "source": "digimon.net", "source_badge": "디지몬웹",
                    "link": "https://digimon.net/product/goods/", "category": "figure", "timestamp": self.NOW,
                    "snippet": snippet}
        a, b, c, d = crawl.merge_feeds([
            old("발매 2026-12-19 · 4,378円(税込)"), old("2026年12月発送予定 · 7150"),
            old("디지몬 공식 사이트 상품 정보"), old("2026年12月発送予定", title="[공식] 소식")], [], now_ts=self.NOW)
        self.assertEqual((a["release_date"], a["release_until"]), ("2026-12-19", "2026-12-19"))
        self.assertEqual((b["release_date"], b["release_until"]), ("2026-12-01", "2026-12-31"))
        self.assertEqual(a["snippet"], "발매 2026-12-19 · 4,378엔(세금 포함)")
        self.assertEqual(b["snippet"], "발송 2026년 12월 · 7,150엔")
        self.assertNotIn("release_until", c)
        self.assertEqual(c["snippet"], "디지몬 공식 사이트 상품 정보")
        self.assertNotIn("release_until", d)
        # 다음 실행에서 다시 읽어도 그대로
        again = crawl.merge_feeds([dict(a), dict(b)], [], now_ts=self.NOW)
        self.assertEqual(again, [a, b])


class GroupTest(unittest.TestCase):
    """같은 소식 묶기"""
    NOW = int(datetime(2026, 12, 15, 12, tzinfo=crawl.KST).timestamp())

    def _groups(self, *rows):
        """rows = (id, 배지, 출처, 제목[, 몇 시간 뒤, 원제]) → 묶음별 id 목록(대표 먼저), 혼자인 글은 빠짐"""
        items = []
        for id_, badge, source, title, *rest in rows:
            item = {"id": id_, "source_badge": badge, "source": source, "title": title,
                    "timestamp": self.NOW + (rest[0] if rest else 0) * 3600}
            if len(rest) > 1:
                item["title_orig"] = rest[1]
            items.append(item)
        before = [x["id"] for x in items]
        self.assertIs(crawl.group_feeds(items), items)
        self.assertEqual([x["id"] for x in items], before, "글을 지우거나 순서를 바꾸면 안 됨")
        groups = {}
        for x in items:
            if "group" in x:
                groups.setdefault(x["group"], []).append(x["id"])
        return [[lead, *(i for i in ids if i != lead)] for lead, ids in groups.items()]

    def test_same_news_from_other_media(self):
        self.assertEqual(self._groups(
            ("a", "일본뉴스", "PR TIMES", "[일본뉴스] 『디지몬 테이머즈』 25주년 & 『디지몬 세이버즈』 20주년 기념 POPUP SHOP이 그랑엔타스 아키하바라에서 개최 결정!"),
            ("b", "일본뉴스", "Infoseek", "[일본뉴스] 『디지몬 테이머즈』 25주년 & 『디지몬 세이버즈』 20주년 기념 POPUP SHOP이 그랑엔타스 아키하바라에서 개최 결정!", 1),
            ("c", "뉴스", "아무매체", "디지몬 테이머즈 25주년 & 디지몬 세이버즈 20주년 기념 팝업 스토어, 그란엔타스 아키하바라에서 개최", 30),
            ("d", "뉴스", "다른매체", "디지몬 슈퍼럼블, 19일 4주년 업데이트 진행", 2)), [["c", "a", "b"]])  # 한국어 원문이 대표

    def test_different_numbers_or_names(self):
        pairs = [
            ("디지몬 카드 게임 부스터 세트 특집 공식 트레일러 공개 [BT-27]", "디지몬 카드 게임 부스터 세트 특집 공식 트레일러 공개 [EX-13]"),
            ("디지몬 카드 게임 부스터 세트 특집 공식 트레일러 공개 [BT-13]", "디지몬 카드 게임 부스터 세트 특집 공식 트레일러 공개 [EX-13]"),
            ("디지몬 월드 리:디지타이즈 디코드 타이가 편 플레이 영상 파트 21", "디지몬 월드 리:디지타이즈 디코드 타이가 편 플레이 영상 파트 22"),
            ("11월 20일 발매 예정인 최신 카드를 소개합니다. 오늘 공개할 카드는 「쉬라몬」", "11월 20일 발매 예정인 최신 카드를 소개합니다. 오늘 공개할 카드는 「파닥몬」"),
            ("디지몬 스토리 타임 스트레인저 - 영웅의 유지. 캐릭터 공개 트레일러", "디지몬 스토리 타임 스트레인저 - 영웅의 유지. 캐릭터 소개 유우타"),
            ("디지몬 알리시온 - 공식 개요 트레일러", "디지몬 알리시온 - 공식 신규 진화 트레일러"),
            ("디지몬 스토리 타임 스트레인저 - 영웅의 유지 캐릭터 소개 유카", "디지몬 스토리 타임 스트레인저 - 영웅의 유지 캐릭터 소개 유우타"),
            ("디지몬 스토리 타임 스트레인저 영웅의 유지 확장팩 스토리 트레일러 공개", "디지몬 스토리 타임 스트레인저 영웅의 유지 확장팩 전투 트레일러 공개"),
            ("디지몬 시리즈 30주년 기념 스페셜 콘서트 서울 공연 개최", "디지몬 시리즈 30주년 기념 스페셜 콘서트 서울 공연 개최 취소"),
            ("디지몬 시리즈 30주년 기념 팝업 스토어 서울 개최 결정", "디지몬 시리즈 30주년 기념 팝업 스토어 부산 개최 결정"),
            ("디지몬 다마고치 30주년 기념 세트 예약 실시 안내", "디지몬 다마고치 30주년 기념 세트 2차 예약 실시 안내"),
            ("「디지몬 어드벤처」 메지루시 액세서리가 최고로 뜨겁다! 유년기 디지몬", "「디지몬 어드벤처」 메지루시 액세서리 제3탄이 최고로 뜨겁다! 유년기 디지몬"),
            ("Digimon Card Game Alternate Art Card revealed for Agumon", "Digimon Card Game Alternate Art Card revealed for Gabumon"),
        ]
        for x, y in pairs:
            self.assertEqual(self._groups(("x", "해외뉴스", "A", x), ("y", "해외뉴스", "B", y)), [], (x, y))

    def test_same_source_needs_same_text(self):
        self.assertEqual(self._groups(
            ("a", "루리웹", "루리웹 콘솔뉴스", "[루리웹] 디지몬 스토리 타임 스트레인저 - 영웅의 유지. 캐릭터 소개 유카"),
            ("b", "루리웹", "루리웹 PC뉴스", "[루리웹] 디지몬 스토리 타임 스트레인저 - 영웅의 유지. 캐릭터 소개 유우타")), [])
        self.assertEqual(self._groups(
            ("a", "X(트위터)", "X(트위터)", "[트윗] 새로운 CD가 입고되었습니다 #디지몬어드벤처 #홍대 #애니메이트 에서 만나요 - X"),
            ("b", "인스타그램", "Instagram", "[인스타] 새로운 CD가 입고되었습니다 #디지몬어드벤처 #홍대 #애니메이트 에서 만나", 1),
            ("c", "X(트위터)", "X(트위터)", "[트윗] 새로운 CD가 입고되었습니다 #디지몬어드벤처 #부산 #애니메이트 에서 만나요 - X")), [["a", "b"]])
        self.assertEqual(self._groups(
            ("a", "디지몬웹", "digimon.net", "[공식 상품] 디지몬 케이스 이레몬 펜들럼 COLOR"),
            ("b", "디지몬웹", "digimon.net", "[공식 상품] 디지몬 케이스 이레몬 펜들럼 COLOR 2"),
            ("c", "디지몬웹", "digimon.net", "[공식 상품] 디지몬 케이스 이레몬 펜들럼 COLOR 2", 1)), [["b", "c"]])
        # 다른 매체 글을 사이에 두고도 섞이지 않음
        self.assertEqual(self._groups(
            ("a", "해외뉴스", "IGN", "디지몬 스토리 타임 스트레인저 영웅의 유지 확장팩 스토리 트레일러"),
            ("b", "해외뉴스", "Gematsu", "디지몬 스토리 타임 스트레인저 영웅의 유지 확장팩 스토리 트레일러 공개", 1),
            ("c", "해외뉴스", "IGN", "디지몬 스토리 타임 스트레인저 영웅의 유지 확장팩 전투 트레일러 공개", 2)), [["a", "b"]])

    def test_photo_page_and_repost(self):
        self.assertEqual(self._groups(
            ("p", "일본뉴스", "オリコンニュース", "[일본뉴스] 이미지·사진 | 디지몬 신 프로젝트 시동! 의문의 일러스트 공개 2번째 장"),
            ("q", "일본뉴스", "オリコンニュース", "[일본뉴스] 이미지·사진 | 디지몬 신 프로젝트 시동! 의문의 일러스트 공개 5번째 장"),
            ("a", "일본뉴스", "Yahoo!ニュース", "[일본뉴스] 디지몬 신 프로젝트 시동! 의문의 일러스트 공개 (오리콘)", 3)), [["a", "p", "q"]])

    def test_translation_differs_but_original_is_same(self):
        ja = "デジモン30周年記念の完全新作アニメが発表、シリーズ初の学園もの"
        self.assertEqual(self._groups(
            ("a", "일본뉴스", "A", "[일본뉴스] 디지몬 서른 돌 새 애니 공개, 첫 학교 이야기", 0, ja),
            ("b", "일본뉴스", "B", "[일본뉴스] 완전 신작 애니메이션이 발표된 디지몬 시리즈", 1, ja)), [["a", "b"]])

    def test_window_and_official_lead(self):
        title = "Precious G.E.M. 시리즈 디지몬 어드벤처 우리들의 워 게임 오메가몬 재판"
        self.assertEqual(self._groups(
            ("a", "하비뉴스", "하비워치", "[하비뉴스] " + title),
            ("b", "디지몬웹", "digimon.net", "[공식 상품] " + title, 71),
            ("c", "일본뉴스", "Gamer", "[일본뉴스] " + title, 73)), [["b", "a"]])

    def test_wikimon_cards_by_day(self):
        self.assertEqual(self._groups(
            ("a", "위키몬", "Wikimon", "[위키몬 신규] BT27-057 (DCG)"),
            ("b", "위키몬", "Wikimon", "[위키몬 신규] SD01-04 (DCG)", 2),
            ("c", "위키몬", "Wikimon", "[위키몬 신규] BT27-061 (DCG)", 13),   # 다음 날(한국 시각)
            ("d", "위키몬", "Wikimon", "[위키몬 신규] 감마몬"),
            ("e", "위키몬", "Wikimon", "[위키몬 신규] 감마몬"),
            ("f", "위키몬", "Wikimon", "[위키몬 신규] EX-14")), [["a", "b"]])

    def test_group_is_recomputed(self):
        items = [{"id": "a", "title": "디지몬", "source": "A", "source_badge": "뉴스", "timestamp": self.NOW, "group": "gone"}]
        self.assertNotIn("group", crawl.group_feeds(items)[0])


class MergeTest(unittest.TestCase):
    NOW = int(datetime(2026, 11, 13, tzinfo=crawl.KST).timestamp())

    def _item(self, id_, ts, **kw):
        base = {"id": id_, "title": "디지몬 소식", "source": "digimon.net", "source_badge": "디지몬웹",
                "link": f"https://digimon.net/{id_}", "category": "game", "category_name": "게임/공식애니",
                "timestamp": ts, "created_at": crawl.format_display_date(ts)}
        base.update(kw)
        return base

    def test_keep_first_seen(self):
        old = self._item("a", self.NOW - 86400)
        new = self._item("a", self.NOW, keep_first_seen=True)
        out = crawl.merge_feeds([old], [new], now_ts=self.NOW)
        self.assertEqual(out[0]["timestamp"], self.NOW - 86400)
        self.assertNotIn("keep_first_seen", out[0])

    def test_first_seen(self):
        # 이 필드가 생기기 전부터 있던 글: 다시 수집돼도 붙이지 않음
        legacy = self._item("legacy", self.NOW - 86400)
        # 이미 처음 본 시각이 있는 글: 그대로
        known = self._item("known", self.NOW - 7200, first_seen=self.NOW - 3600)
        # 처음 받는 글: 날짜가 열흘 전이어도(늦게 수집) 지금 시각
        late = self._item("late", self.NOW - 10 * 86400)
        out = crawl.merge_feeds([legacy, known], [self._item("legacy", self.NOW - 86400),
                                                  self._item("known", self.NOW - 7200, first_seen=1), late], now_ts=self.NOW)
        got = {x["id"]: x.get("first_seen") for x in out}
        self.assertEqual(got, {"legacy": None, "known": self.NOW - 3600, "late": self.NOW})
        # 다음 실행에도 바뀌지 않음, 이상한 값은 버림
        out2 = crawl.merge_feeds(out + [self._item("bad", self.NOW, first_seen="x")], [], now_ts=self.NOW + 3600)
        self.assertEqual({x["id"]: x.get("first_seen") for x in out2}, {**got, "bad": None})

    def test_first_seen_survives_dedupe(self):
        # 구글 뉴스의 같은 제목 재배포 기사가 새로 들어와 대표가 바뀌어도 새 글로 보이지 않음
        news = lambda id_, ts, **kw: self._item(id_, ts, link=f"https://news.google.com/rss/articles/{id_}",
                                                 source="게임메카", source_badge="뉴스", title="[뉴스] 디지몬 신작", **kw)
        old = news("old", self.NOW - 3600)
        out = crawl.merge_feeds([old], [news("repost", self.NOW - 7200)], now_ts=self.NOW)
        self.assertEqual([(x["id"], x.get("first_seen")) for x in out], [("repost", None)])
        old2 = news("old", self.NOW - 3600, first_seen=self.NOW - 3000)
        out = crawl.merge_feeds([old2], [news("repost", self.NOW - 7200)], now_ts=self.NOW)
        self.assertEqual([(x["id"], x.get("first_seen")) for x in out], [("repost", self.NOW - 3000)])

    def test_retention(self):
        old = self._item("old", self.NOW - (crawl.RETENTION_DAYS + 1) * 86400)
        fresh = self._item("fresh", self.NOW - 3600)
        out = crawl.merge_feeds([old, fresh], [], now_ts=self.NOW)
        self.assertEqual([x["id"] for x in out], ["fresh"])


class RuliwebTest(unittest.TestCase):
    """robots.txt 가 막는 검색 주소 대신 게시판을 그대로 받아 제목으로 고름"""

    @staticmethod
    def _row(no, title, cls="table_body blocktarget", board="family/242/board/300017"):
        return (f'<tr class="{cls}"><td class="subject"><a class="text_over" '
                f'href="https://bbs.ruliweb.com/{board}/read/{no}?">{title}</a></td><td class="time">2026.12.23</td></tr>')

    def _run(self, func, pages):
        """pages: {주소 끝 → 행 HTML}. 받은 주소와 결과를 돌려줌"""
        urls = []

        def fake_get(url, *a, **kw):
            urls.append(url)
            body = next((h for end, h in pages.items() if url.endswith(end)), "")
            return mock.Mock(status_code=200, text=f"<table>{body or self._row(1, '다른 글')}</table>")

        with mock.patch.object(crawl, "http_get", fake_get), mock.patch.object(crawl.time, "sleep"):
            return urls, func()

    def test_no_url_blocked_by_robots(self):
        blocked = ("/search", "cate=", "view=", "search_type=", "search_key=", "orderby=", "range=", "custom_list=")
        for func in (crawl.crawl_ruliweb_hobby, crawl.crawl_ruliweb_game_and_anime):
            urls, _ = self._run(func, {})
            self.assertTrue(urls)
            for url in urls:
                self.assertFalse([b for b in blocked if b in url], url)

    def test_hobby_filter_and_paging(self):
        _, items = self._run(crawl.crawl_ruliweb_hobby, {
            "300017": self._row(9, "[알림] 디지몬 공지", cls="table_body notice inside")
            + self._row(10, "[플렉스] 고질라X디지몬 오메가몬(2)") + self._row(11, "건담 프론티어 예약")
            + self._row(12, "프론티어 아그니몬 피규어"),
            "?page=2": self._row(12, "프론티어 아그니몬 피규어") + self._row(13, "디지바이스 재판매"),
        })
        self.assertEqual([x["title"] for x in items], ["[플렉스] 고질라X디지몬 오메가몬", "프론티어 아그니몬 피규어", "디지바이스 재판매"])
        # 검색으로 받던 때와 같은 링크 → 같은 id (이미 있는 글이 새 글로 또 들어오지 않음)
        self.assertEqual(items[0]["link"], "https://bbs.ruliweb.com/family/242/board/300017/read/10")

    def test_game_board_keeps_digimon_only(self):
        _, items = self._run(crawl.crawl_ruliweb_game_and_anime, {
            "1001?page=3": self._row(21, "디지몬 스토리 신규 영상", board="news/board/1001") + self._row(22, "디지털 싱글 발매", board="news/board/1001"),
        })
        self.assertEqual([(x["title"], x["source"]) for x in items], [("[루리웹] 디지몬 스토리 신규 영상", "루리웹 콘솔뉴스")])

    def _run_after(self, prev, days):
        """직전 상태 prev 로 모형정보를 수집. days: 장마다 마지막 글의 날짜. 받은 장 수와 결과·상태"""
        calls = []

        def fake_get(url, *a, **kw):
            page = len(calls) + 1
            calls.append(url)
            row = self._row(100 + page, f"디지몬 {page}").replace("2026.12.23", days[min(page, len(days)) - 1])
            return mock.Mock(status_code=200, text=f"<table>{row}</table>")

        with mock.patch.object(crawl, "http_get", fake_get), mock.patch.object(crawl.time, "sleep"), \
                mock.patch.dict(crawl.PREV_SOURCES, {"모형": prev} if prev else {}, clear=True), \
                mock.patch.dict(crawl.SOURCE_ERRORS, {}, clear=True):
            items, status = crawl._run_source("모형", crawl.crawl_ruliweb_hobby)
        return len(calls), items, status

    def test_catches_up_only_after_failure(self):
        days = ["2026.12.24", "2026.12.23", "2026.12.22", "2026.12.21", "2026.12.20"]
        last_ok = int(datetime(2026, 12, 22, 9, tzinfo=crawl.KST).timestamp())
        self.assertEqual(self._run_after(None, days)[0], 2)
        self.assertEqual(self._run_after({"errors": 0, "last_ok": last_ok}, days)[0], 2)
        # 22일 글은 9시 뒤에 올라왔을 수 있으므로 21일 글이 나올 때까지
        n, items, status = self._run_after({"errors": 1, "last_ok": last_ok}, days)
        self.assertEqual((n, len(items)), (4, 4))
        self.assertGreater(status["last_ok"], last_ok)
        # 끝없이 거슬러 가지 않음
        self.assertEqual(self._run_after({"errors": 1, "last_ok": 1}, days)[0], crawl.RULIWEB_MAX_PAGES)

    def test_failure_keeps_last_ok_and_earlier_pages(self):
        def fake_get(url, *a, **kw):
            if "page=2" in url:
                raise crawl.requests.ConnectTimeout("막힘")
            return mock.Mock(status_code=200, text=f"<table>{self._row(1, '디지몬 첫 장')}</table>")

        with mock.patch.object(crawl, "http_get", fake_get), mock.patch.object(crawl.time, "sleep"), \
                mock.patch.dict(crawl.PREV_SOURCES, {"모형": {"errors": 1, "last_ok": 1000}}, clear=True), \
                mock.patch.dict(crawl.SOURCE_ERRORS, {}, clear=True):
            items, status = crawl._run_source("모형", crawl.crawl_ruliweb_hobby)
        self.assertEqual((len(items), status["errors"], status["last_ok"]), (1, 1, 1000))

    def test_layout_change_is_reported(self):
        with mock.patch.object(crawl, "http_get", return_value=mock.Mock(status_code=200, text="<p>점검</p>")), \
                mock.patch.object(crawl, "log_error") as err:
            self.assertEqual(crawl.crawl_ruliweb_hobby(), [])
        err.assert_called_once()


if __name__ == "__main__":
    unittest.main()
