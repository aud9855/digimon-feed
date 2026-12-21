"""도감 빌드·Wikimon 수집 테스트 (네트워크 없음)

실행: python -m unittest discover -s tests
"""
import collections
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
import build_dex  # noqa: E402
import collect_wikimon  # noqa: E402
from wiki_titles import guess_title, wiki_title  # noqa: E402


class WikiTitleTest(unittest.TestCase):
    def test_guess_from_official_name(self):
        cases = {
            "YUKINAMON": "Yukinamon",
            "CRANIUMMON + ENBARRMON": "Craniummon + Enbarrmon",
            "TITAMON+SKULLMON": "Titamon + Skullmon",
            "ARMAMON:BURSTMODE": "Armamon: Burst Mode",
            "": "",
        }
        self.assertEqual({k: guess_title(k) for k in cases}, cases)
        self.assertEqual(guess_title(None), "")

    def test_api_name_then_manual_then_guess(self):
        manual = {"zombieplutomon": "Zombie Plutomon", "agumon": "틀린 값"}
        self.assertEqual(wiki_title({"dir": "agumon", "api_name": "Agumon"}, manual), "Agumon")
        self.assertEqual(wiki_title({"dir": "zombieplutomon", "name_en": "ZOMBIEPLUTOMON"}, manual), "Zombie Plutomon")
        self.assertEqual(wiki_title({"dir": "rootmon", "name_en": "ROOTMON"}, manual), "Rootmon")

    def test_manual_titles_point_to_real_entries(self):
        with open(os.path.join(ROOT, "data", "wikimon", "titles.json"), encoding="utf-8") as f:
            manual = json.load(f)
        with open(os.path.join(ROOT, "public", "data", "dex.json"), encoding="utf-8") as f:
            dirs = {e.get("dir") for e in json.load(f)["digimons"]}
        self.assertEqual(set(manual) - dirs, set())


class CollectTest(unittest.TestCase):
    DEX = [
        {"no": "0001", "dir": "agumon", "api_name": "Agumon", "api_id": 1},
        {"no": "0100", "dir": "zombieplutomon", "name_en": "ZOMBIEPLUTOMON"},
        {"no": "0101", "dir": "agumon_2", "name_en": "AGUMON"},  # Digi-API 와 이름이 겹치는 경우
    ]

    def test_titles_include_new_digimon(self):
        titles, by_norm = collect_wikimon.dex_titles(self.DEX, {"zombieplutomon": "Zombie Plutomon"})
        self.assertEqual(titles, ["Agumon", "Zombie Plutomon"])
        self.assertEqual(by_norm, {"agumon": "Agumon", "zombieplutomon": "Zombie Plutomon"})

    def test_new_page_keeps_link_to_new_digimon(self):
        _, by_norm = collect_wikimon.dex_titles(self.DEX, {"zombieplutomon": "Zombie Plutomon"})
        page = {"title": "Agumon", "revisions": [{"slots": {"main": {"content":
                "==Evolves From==\n* [[Koromon]]\n==Evolves To==\n* [[Zombie Plutomon]] {{ref|[[Digimon World]]}}\n==Other==\n"}}}]}
        out = {}
        collect_wikimon.process_pages({"query": {"pages": [page]}}, {"Agumon": "Agumon"}, by_norm, out, collections.Counter())
        self.assertEqual(out["Agumon"]["from"], [])
        self.assertEqual([x["t"] for x in out["Agumon"]["to"]], ["Zombie Plutomon"])

    def test_partial_run_keeps_full_report(self):
        with tempfile.TemporaryDirectory() as d:
            report, evo = os.path.join(d, "report.md"), os.path.join(d, "evolutions.json")
            with mock.patch.multiple(collect_wikimon, REPORT_FILE=report, OUT_FILE=evo):
                collect_wikimon.save({}, collections.Counter(no_source=1), [])  # 보고가 없으면 만듦
                with open(report, encoding="utf-8") as f:
                    first = f.read()
                collect_wikimon.save({}, collections.Counter(no_source=2), [])
                with open(report, encoding="utf-8") as f:
                    self.assertEqual(f.read(), first)
                collect_wikimon.save({}, collections.Counter(no_source=3, refresh=1), [])
                with open(report, encoding="utf-8") as f:
                    self.assertIn("출처 없음 3", f.read())


class CollectMainTest(unittest.TestCase):
    """main() 을 가짜 응답으로 실행"""

    def run_main(self, folder, pages):
        dex = os.path.join(folder, "dex.json")
        with open(dex, "w", encoding="utf-8") as f:
            json.dump({"digimons": CollectTest.DEX[:2]}, f)
        out = os.path.join(folder, "evolutions.json")
        with mock.patch.multiple(collect_wikimon, DEX_FILE=dex, OUT_FILE=out, REPORT_FILE=os.path.join(folder, "report.md"),
                                 TITLES_FILE=os.path.join(folder, "titles.json"),
                                 fetch_batch=lambda *a, **k: {"query": {"pages": pages}}), \
                mock.patch.object(sys, "argv", ["collect_wikimon.py", "--delay", "0"]), mock.patch("builtins.print") as log:
            collect_wikimon.main()
        with open(out, encoding="utf-8") as f:
            return json.load(f), " ".join(str(c.args[0]) for c in log.call_args_list)

    def test_added_titles_and_no_date_only_save(self):
        old = {"updated": "2000-01-01", "digimons": {"Agumon": {"from": [], "to": []}}}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "evolutions.json"), "w", encoding="utf-8") as f:
                json.dump(old, f)
            # 제목을 못 찾으면 경고만 하고 파일은 그대로 (날짜만 바뀐 커밋 방지)
            saved, log = self.run_main(d, [{"title": "Zombieplutomon", "missing": True}])
            self.assertEqual(saved, old)
            self.assertIn("::warning::", log)
            self.assertIn("Zombieplutomon", log)
            text = "==Evolves From==\n* [[Agumon]]\n==Other==\n"
            saved, _ = self.run_main(d, [{"title": "Zombieplutomon", "revisions": [{"slots": {"main": {"content": text}}}]}])
            self.assertEqual(saved["added"], ["Zombieplutomon"])
            self.assertEqual(saved["digimons"]["Zombieplutomon"]["from"][0]["t"], "Agumon")
            self.assertNotEqual(saved["updated"], "2000-01-01")


class BucketTest(unittest.TestCase):
    ENTRIES = [
        {"no": "0001", "dir": "agumon", "api_name": "Agumon", "api_id": 101},
        {"no": "0002", "dir": "gabumon", "api_name": "Gabumon", "api_id": 102},
        {"no": "1328", "dir": "sekkamon", "name_en": "SEKKAMON"},
        {"no": "1329", "dir": "yukinamon", "name_en": "YUKINAMON"},
        {"no": "0797", "dir": "neo", "name_en": "NEO"},
        {"no": "1400", "dir": "notyetmon", "name_en": "NOTYETMON"},  # 아직 안 받은 디지몬
    ]

    def build(self, wk, added=("Sekkamon", "Yukinamon", "Neo"), entries=None):
        def fake_load(path, default=None):
            return {"digimons": wk, "added": added} if path == build_dex.WIKIMON_FILE else {}
        with mock.patch.object(build_dex, "load", fake_load), mock.patch("builtins.print"):
            return build_dex.build_wikimon_buckets(entries or self.ENTRIES)

    def test_new_digimon_and_reverse_links(self):
        src = [["game", "Digimon World"]]
        got = self.build({
            "Agumon": {"from": [], "to": [{"t": "Gabumon", "src": src}, {"t": "Sekkamon", "src": [["anime", "A"]]}]},
            "Gabumon": {"from": [], "to": []},
            "Sekkamon": {"from": [{"t": "Agumon", "src": src}, {"t": "Gabumon", "src": src, "with": ["Agumon"], "cond": "with Agumon"}],
                         "to": [{"t": "Yukinamon", "src": src}]},
            "Yukinamon": {"from": [], "to": []},
            "Neo": {"from": [], "to": []},
        })
        self.assertEqual(sorted(got), ["1", "n13", "n7"])
        # 문서에 이미 있는 진화는 그대로(뒤집은 것으로 바꾸거나 더하지 않음)
        self.assertEqual({r["n"]: r["w"] for r in got["1"]["101"]["t"]}, {"0002": ["Digimon World"], "1328": ["A"]})
        # 옛 문서에 없던 새 디지몬은 새 디지몬 쪽 기록으로 채움. 함께 진화하는 디지몬과 조건도 유지
        self.assertEqual(got["1"]["102"], {"t": [{"n": "1328", "c": ["game"], "w": ["Digimon World"], "p": ["0001"], "x": "with Agumon"}]})
        # 새 디지몬끼리: 한쪽 문서에만 있어도 양쪽에 나옴
        self.assertEqual([r["n"] for r in got["n13"]["1329"]["f"]], ["1328"])
        self.assertEqual(got["n13"]["1328"]["wiki"], "Sekkamon")
        # 진화가 없는 문서는 링크 제목만. 추측한 진화를 만들지 않음
        self.assertEqual(got["n7"]["0797"], {"wiki": "Neo"})

    def test_links_survive_when_api_adds_the_digimon(self):
        """Digi-API 에 나중에 추가돼 api_name·api_id 가 생겨도(표기가 달라도) 양쪽 진화가 남음"""
        src = [["game", "Digimon World"]]
        wk = {"Agumon": {"from": [], "to": []}, "Gabumon": {"from": [], "to": []},
              "Yukinamon": {"from": [{"t": "Agumon", "src": src}], "to": []}}
        for name in ("Yukinamon", "Yuki Namon"):
            entries = [{**e, "official": True, **({"api_name": name, "api_id": 1500} if e["no"] == "1329" else {})} for e in self.ENTRIES]
            got = self.build(wk, ["Yukinamon"], entries)
            self.assertEqual([r["n"] for r in got["1"]["101"]["t"]], ["1329"], name)
            self.assertEqual([r["n"] for r in got["15"]["1500"]["f"]], ["0001"], name)
            # 새 표기로 문서를 한 번 더 받아도 중복 없음
            got = self.build({**wk, name: wk["Yukinamon"]}, ["Yukinamon", name], entries)
            self.assertEqual([r["n"] for r in got["1"]["101"]["t"]], ["1329"], name)

    def test_one_sided_old_links_are_not_invented(self):
        got = self.build({"Agumon": {"from": [], "to": [{"t": "Gabumon", "src": [["game", "G"]]}]}, "Gabumon": {"from": [], "to": []}}, [])
        self.assertEqual(got, {"1": {"101": {"t": [{"n": "0002", "c": ["game"], "w": ["G"]}]}}})

    def test_stale_buckets_removed(self):
        with tempfile.TemporaryDirectory() as d:
            for fn in ("1.json", "n3.json", "n13.json", "메모.json"):
                with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
                    f.write("{}")
            with mock.patch.object(build_dex, "EVO_DIRS", [d]), mock.patch("builtins.print"):
                build_dex.write_evo_buckets({"1": {}, "n13": {}})
            self.assertEqual(sorted(os.listdir(d)), ["1.json", "n13.json", "메모.json"])


if __name__ == "__main__":
    unittest.main()
