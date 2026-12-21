"""Digi-API 에 없는 공식 디지몬(주로 최신 디지몬)의 Wikimon 문서 제목

공식 영문 표기는 전부 대문자(YUKINAMON)라 문서 제목(Yukinamon)으로 바꿔야 한다.
띄어쓰기가 있는 이름(ZOMBIEPLUTOMON → Zombie Plutomon)은 글자만으로 알 수 없어 data/wikimon/titles.json 에 적는다.
제목이 틀리면 수집할 때 "찾지 못한 제목"으로 보고되니 그 파일에 {"공식 디렉터리명": "문서 제목"} 을 더한다.
"""
import re

TITLES_FILE = "data/wikimon/titles.json"


def guess_title(name_en):
    """'TITAMON+SKULLMON' → 'Titamon + Skullmon', 'ARMAMON:BURSTMODE' → 'Armamon: Burst Mode'"""
    parts = [p.strip().capitalize() for p in (name_en or "").split("+")]
    parts = [re.sub(r":\s*(\w+?)\s*mode$", lambda m: f": {m.group(1).capitalize()} Mode", p) for p in parts]
    return " + ".join(p for p in parts if p)


def wiki_title(entry, manual):
    """도감 항목 → Wikimon 제목 (Digi-API 에 있는 디지몬과 공식 외 디지몬은 api_name 을 그대로 씀)"""
    if entry.get("api_name"):
        return entry["api_name"]
    return manual.get(entry.get("dir")) or guess_title(entry.get("name_en"))
