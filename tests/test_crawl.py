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

    def test_retention(self):
        old = self._item("old", self.NOW - (crawl.RETENTION_DAYS + 1) * 86400)
        fresh = self._item("fresh", self.NOW - 3600)
        out = crawl.merge_feeds([old, fresh], [], now_ts=self.NOW)
        self.assertEqual([x["id"] for x in out], ["fresh"])


if __name__ == "__main__":
    unittest.main()
