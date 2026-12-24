"""도감 데이터 빌드

입력
  data/official/reference.json        공식 도감 기본 정보 (collect_official.py)
  public/data/digimon_all_index.json  Digi-API 인덱스 (generate_digidex.py) — 그림, 한국 더빙명
  data/official/api_map.json          (선택) 공식 디렉터리명 → Digi-API 이름 수동 매핑
  data/wikimon/evolutions.json        Wikimon 진화 (collect_wikimon.py)
  data/game_evolutions.json           (선택, 나중에) 게임 진화

출력
  public/data/dex.json, docs/data/dex.json   앱이 읽는 도감 데이터
  public|docs/data/evo/<n>.json               Wikimon 진화 (api_id // 100 단위 조각, 항목이 없어진 조각은 지움)
  public|docs/data/evo/n<n>.json              같은 것, Digi-API 에 없는 공식 디지몬 (도감 번호 // 100 단위, 열쇠는 도감 번호)
  data/official/ex_numbers.json               EX 번호 원장 {api_id: 번호} — 한 번 매긴 EX 번호는 고정
  data/official/match_report.md               Digi-API 연결 결과 (확인용)

규칙
  - 번호: 공식 도감은 data/official/numbers.json 번호 그대로, 공식에 없는 Digi-API 디지몬은 EX-0001 부터.
    EX 번호는 ex_numbers.json 에 고정하고 새로 생긴 것만 Digi-API id 순으로 뒤에 이어 붙임
    (진화 조각의 "n"·즐겨찾기 등이 Digi-API 목록 변화로 밀리지 않도록. 공식에 연결되어 빠진 번호는 다시 쓰지 않음)
  - 관련 디지몬: 공식 "관련된 디지몬" 목록 그대로. 진화 관계가 아니므로 진화 전/후로 추측하지 않음
  - 진화 전/후: 출처가 확실한 진화 데이터(data/game_evolutions.json)가 있을 때만
"""
import difflib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jsonio import load_json as load, write_json, write_text  # noqa: E402
from wiki_titles import TITLES_FILE, wiki_title  # noqa: E402

REF_FILE = "data/official/reference.json"
INDEX_FILE = "public/data/digimon_all_index.json"
API_MAP_FILE = "data/official/api_map.json"
GAME_EVO_FILE = "data/game_evolutions.json"
APPMON_FILE = "data/official/appmon.json"
WIKIMON_FILE = "data/wikimon/evolutions.json"
EX_FILE = "data/official/ex_numbers.json"
EVO_DIRS = ["public/data/evo", "docs/data/evo"]
OUT_FILES = ["public/data/dex.json", "docs/data/dex.json"]
REPORT_FILE = "data/official/match_report.md"

# 공식 사이트 표기 → 앱 표기
LEVEL_NAME = {"유아기Ⅰ": "유년기 I", "유년기Ⅰ": "유년기 I", "유년기Ⅱ": "유년기 II"}
API_LEVEL = {"Baby I": "유년기 I", "Baby II": "유년기 II", "Child": "성장기", "Adult": "성숙기",
             "Perfect": "완전체", "Ultimate": "궁극체", "Armor": "아머체", "Hybrid": "하이브리드체", "Unknown": "불명"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def split_level(raw):
    """'성숙기(크로스워즈)' → ('성숙기', True)"""
    raw = (raw or "").strip()
    xros = "크로스워즈" in raw
    base = re.sub(r"\(?크로스워즈\)?", "", raw).strip() or ("크로스워즈" if xros and not raw.replace("크로스워즈", "") else "")
    return LEVEL_NAME.get(base, base) or "불명", xros


def candidates(name_en):
    """공식 영문 표기에서 Digi-API 이름 후보(정규화) 만들기"""
    s = (name_en or "").strip()
    out = [s]
    m = re.match(r"(.+?)[-_ ]X$", s, re.I)
    if m:
        out.append(f"{m.group(1)} (X-Antibody)")
    m = re.match(r"(.+?)[-_ ](2006)$", s)
    if m:
        out.append(f"{m.group(1)} (2006 Anime Version)")
    m = re.match(r"(.+?)[-_ ](XWARS|2010)$", s, re.I)
    if m:
        out.append(f"{m.group(1)} (2010 Anime Version)")
        out.append(m.group(1))
    m = re.match(r"(.+?):\s*(.+?)MODE$", s, re.I)
    if m:
        out.append(f"{m.group(1)}({m.group(2)} Mode)")
    out.append(re.sub(r"[-_ ](\d+|[A-Z])$", "", s))  # WHAMON_2, COREDRAMON_B 등 꼬리 제거
    return [x for x in (norm(x) for x in out) if x]


CAT_ORDER = ["anime", "game", "tcg", "device", "other"]


def cat_rank(c):
    return CAT_ORDER.index(c) if c in CAT_ORDER else len(CAT_ORDER)


def reverse_links(wk, added, no_by_name):
    """나중에 받은 문서(added)에만 적힌 진화를 상대 쪽에도 보이게 뒤집음 → {상대 번호: {"from": [...], "to": [...]}}

    예전에 받은 문서에는 그때 도감에 없던 새 디지몬이 빠져 있다. 전체를 다시 받지 않아도 양쪽이 이어진다.
    """
    out = {}
    for title in added:
        for key, back in (("from", "to"), ("to", "from")):
            for it in wk.get(title, {}).get(key, []):
                if it["t"] in no_by_name:
                    out.setdefault(no_by_name[it["t"]], {"from": [], "to": []})[back].append({**it, "t": title})
    return out


def link_titles(entries, wk, manual):
    """도감 항목과 Wikimon 문서를 이음 → ({번호: 문서 제목}, {제목: 번호})

    Digi-API 에 없던 디지몬은 만든 제목으로 받아 둔다. 나중에 Digi-API 에 다른 표기로 추가돼도
    (Ex Maquinamon ↔ ExMaquinamon) 받아 둔 문서와 상대 문서의 링크가 끊기지 않도록 두 제목을 모두 이 번호로 본다.
    """
    no_by_name = {e["api_name"]: e["no"] for e in entries if e.get("api_name")}
    page = {}
    for e in entries:
        titles = [wiki_title(e, manual)]
        if e.get("official"):
            titles.append(wiki_title({**e, "api_name": None}, manual))
        titles = [t for t in titles if t and no_by_name.setdefault(t, e["no"]) == e["no"]]
        page[e["no"]] = next((t for t in titles if t in wk), None)
    return page, no_by_name


def evo_slot(entry):
    """진화 조각 파일 이름과 그 안의 열쇠. 화면(index.html 의 evoSlot)과 같아야 함"""
    if entry.get("api_id"):
        return str(entry["api_id"] // 100), str(entry["api_id"])
    return f"n{int(entry['no']) // 100}", entry["no"]


def build_wikimon_buckets(entries):
    """{bucket: {열쇠: {"f": [진화 전...], "t": [진화 후...]}}}, 각 항목 {"n": 도감번호, "c": [분류], "w": [작품], "p": [함께 진화 번호], "x": 조건}
    Digi-API 에 없는 디지몬은 화면의 출처 링크에 쓸 문서 제목 "wiki" 도 넣음"""
    saved = load(WIKIMON_FILE, {})
    wk = saved.get("digimons", {})
    if not wk:
        # 진화 데이터가 비었는데 그대로 진행하면 진화 화면이 통째로 비거나 예전 조각이 남음 → 중단
        raise SystemExit(f"{WIKIMON_FILE} 가 없거나 비어 있습니다 — 저장하지 않고 중단")
    page, no_by_name = link_titles(entries, wk, load(TITLES_FILE, {}))
    reverse = reverse_links(wk, saved.get("added", []), no_by_name)
    buckets, count = {}, 0
    for e in entries:
        title = page[e["no"]]
        w, rev = wk.get(title) or {}, reverse.get(e["no"]) or {}
        if not w and not rev:
            continue
        item = {}
        for key, short in (("from", "f"), ("to", "t")):
            by_no = {}
            own = {no_by_name.get(it.get("t")) for it in w.get(key, [])}  # 문서에 이미 있는 진화는 그 문서의 것을 씀
            for it in w.get(key, []) + [r for r in rev.get(key, []) if no_by_name.get(r["t"]) not in own]:
                no = no_by_name.get(it.get("t"))
                if not no or no == e["no"]:
                    continue
                cats = [c for c, _ in it.get("src", [])]
                works = [n for _, n in it.get("src", [])]
                partners = [no_by_name[p] for p in it.get("with", []) if p in no_by_name]
                cond = it.get("cond")
                if no not in by_no:
                    by_no[no] = {"n": no, "_c": set(cats), "w": list(dict.fromkeys(works)), "p": list(dict.fromkeys(partners)), "x": cond}
                else:
                    cur = by_no[no]
                    cur["_c"].update(cats)
                    for wn in works:
                        if wn not in cur["w"]:
                            cur["w"].append(wn)
                    for pn in partners:
                        if pn not in cur["p"]:
                            cur["p"].append(pn)
                    if cond and not cur.get("x"):
                        cur["x"] = cond
            rows = []
            for r in by_no.values():
                cats_sorted = sorted(r.pop("_c"), key=cat_rank)
                row = {"n": r["n"], "c": cats_sorted or ["other"], "w": r["w"]}
                if r["p"]:
                    row["p"] = r["p"]
                if r.get("x"):
                    row["x"] = r["x"]
                rows.append(row)
            rows.sort(key=lambda r: (-len(r["w"]), "anime" not in r["c"]))
            if rows:
                item[short] = rows
        if item:
            count += 1
        if not e.get("api_id") and w:
            item["wiki"] = title  # 진화가 없는 문서도 출처 링크는 맞게
        if item:
            bucket, key = evo_slot(e)
            buckets.setdefault(bucket, {})[key] = item
    if not count:
        raise SystemExit("Wikimon 진화가 도감과 하나도 연결되지 않음 — 저장하지 않고 중단")
    print(f"Wikimon 진화: {count}종")
    return buckets


def write_evo_buckets(buckets):
    """조각 파일 저장 + 이제 항목이 없는 예전 조각 파일 삭제"""
    for d in EVO_DIRS:
        os.makedirs(d, exist_ok=True)
        for n, items in buckets.items():
            write_json(os.path.join(d, f"{n}.json"), items, separators=(",", ":"))
        for fn in os.listdir(d):
            m = re.fullmatch(r"(n?\d+)\.json", fn)
            if m and m.group(1) not in buckets:
                os.remove(os.path.join(d, fn))
                print(f"  오래된 진화 조각 삭제: {d}/{fn}")


def assign_ex_numbers(unmatched):
    """EX 번호 원장(ex_numbers.json) 기준으로 번호를 고정. 새 항목만 id 순으로 뒤에 붙임 → (번호 dict, 원장)"""
    ledger = {str(k): int(v) for k, v in load(EX_FILE, {}).items()}
    next_no = max(ledger.values(), default=0) + 1
    for a in sorted(unmatched, key=lambda x: x["id"]):
        key = str(a["id"])
        if key not in ledger:
            ledger[key] = next_no
            next_no += 1
    return {a["id"]: ledger[str(a["id"])] for a in unmatched}, ledger


def main():
    ref = load(REF_FILE, {"digimons": []})["digimons"]
    api = load(INDEX_FILE, {"digimons": []})["digimons"]
    if not ref or not api:
        # 입력이 비면 도감이 통째로 비거나 EX 번호가 전부 바뀜 → 쓰지 않고 중단
        raise SystemExit(f"입력이 비어 있습니다 (공식 {len(ref)}종, Digi-API {len(api)}종) — 저장하지 않고 중단")
    manual = load(API_MAP_FILE, {})
    dots = load("data/wikimon/dots.json", {})
    tcg = load("data/tcg/cards.json", {})
    api_by_norm = {norm(a["name"]): a for a in api}
    api_by_name = {a["name"]: a for a in api}

    # 1) 공식 ↔ Digi-API 연결
    matched, used, report = {}, set(), {"exact": [], "rule": [], "fuzzy": [], "manual": [], "none": []}
    # 수동 지정을 먼저 확정해서 자동 연결이 같은 Digi-API 항목을 가져가지 않도록 함
    pre = {}
    for o in ref:
        a = api_by_name.get(manual.get(o["directory_name"], ""))
        if a:
            pre[o["directory_name"]] = a
            used.add(a["id"])
    for o in ref:
        d = o["directory_name"]
        level, _ = split_level(o.get("level"))
        hit, how = (pre[d], "manual") if d in pre else (None, None)
        if not hit:
            for i, c in enumerate(candidates(o.get("name_en"))):
                if c in api_by_norm and api_by_norm[c]["id"] not in used:
                    hit, how = api_by_norm[c], ("exact" if i == 0 else "rule")
                    break
        if not hit and norm(o.get("name_en") or ""):
            # 같은 단계 안에서 영문 표기 유사도 비교 (오탈자·표기 차이)
            key = norm(o.get("name_en"))
            pool = [a for a in api if a["id"] not in used and API_LEVEL.get(a.get("level")) == level]
            best = max(pool, key=lambda a: difflib.SequenceMatcher(None, key, norm(a["name"])).ratio(), default=None)
            if best and difflib.SequenceMatcher(None, key, norm(best["name"])).ratio() >= 0.86:
                hit, how = best, "fuzzy"
        name_ko = o.get("name_ko") or ""
        if hit:
            matched[d] = hit
            used.add(hit["id"])
            report[how].append(f"| {o['no']} | {name_ko} | {o.get('name_en') or ''} | {hit['name']} |")
        else:
            report["none"].append(f"| {o['no']} | {name_ko} | {o.get('name_en') or ''} | - |")

    # 2) 도감 항목
    entries, by_dir = [], {}
    for o in ref:
        d = o["directory_name"]
        level, xros = split_level(o.get("level"))
        a = matched.get(d)
        dub = a.get("name_ko") if a else None
        e = {
            "no": f"{o['no']:04d}",
            "official": True,
            "dir": d,
            "name": o.get("name_ko") or o.get("name_en") or d,
            "name_en": o.get("name_en"),
            "level": level,
            "type": o.get("type") or "",
            "attribute": o.get("attribute") or "",
            "url": o.get("url"),
        }
        if xros:
            e["xros"] = True
        if o.get("x_antibody"):
            e["x_antibody"] = True
        if dub and re.search(r"[가-힣]", dub) and norm(dub) != norm(e["name"]) and dub.replace(" ", "") != e["name"].replace(" ", ""):
            e["name_dub"] = dub
        if a:
            e["api_id"] = a["id"]
            e["api_name"] = a["name"]
            if a.get("image"):
                e["image"] = a["image"]
            if a["name"] in dots:
                e["dot_image"] = dots[a["name"]]
            if a["name"] in tcg:
                e["tcg_image"] = tcg[a["name"]]
        e["_related"] = o.get("related", [])
        entries.append(e)
        by_dir[d] = e

    # 공식에 없는 Digi-API 디지몬 → EX (번호는 원장으로 고정, 번호순으로 나열)
    unmatched = [a for a in api if a["id"] not in used]
    ex_no_by_id, ex_ledger = assign_ex_numbers(unmatched)
    for a in sorted(unmatched, key=lambda x: ex_no_by_id[x["id"]]):
        ko = a.get("name_ko") if re.search(r"[가-힣]", a.get("name_ko") or "") else None
        e = {
            "no": f"EX-{ex_no_by_id[a['id']]:04d}",
            "official": False,
            "name": ko or a["name"],
            "name_en": a["name"],
            "level": API_LEVEL.get(a.get("level"), "불명"),
            "type": "",
            "attribute": "",
            "api_id": a["id"],
            "api_name": a["name"],
        }
        if a.get("image"):
            e["image"] = a["image"]
        if a["name"] in dots:
            e["dot_image"] = dots[a["name"]]
        if a["name"] in tcg:
            e["tcg_image"] = tcg[a["name"]]
        entries.append(e)

    # 3) 관련 디지몬: 공식 "관련된 디지몬" 목록을 그대로 (공식 페이지 순서)
    #    ※ 이 목록은 진화 관계가 아님 (예: 밀레니엄몬 ↔ 피라니몬). 단계로 진화 전/후를 추측하지 않음
    #    진화 전/후는 출처가 확실한 데이터(data/game_evolutions.json 등)가 있을 때만 채움
    game = load(GAME_EVO_FILE, {})  # {"<no>": {"prior": [...], "next": [...], "source": "..."}}
    for e in entries:
        no = e["no"]
        evo = {}
        related = list(dict.fromkeys(by_dir[rd]["no"] for rd in e.pop("_related", []) or [] if rd in by_dir and by_dir[rd]["no"] != no))
        if related:
            evo["related"] = related
        if no in game:
            g = game[no]
            for k in ("prior", "next"):
                if g.get(k):
                    evo[k] = g[k]
            if g.get("source"):
                evo["source"] = g["source"]
        if evo:
            e["evolution"] = evo

    # 3-1) Wikimon 진화 (출처 포함) → data/evo/<api_id//100>.json (상세 화면에서 필요한 조각만 받음)
    evo_buckets = build_wikimon_buckets(entries)

    # 아프몬 도감 (공식 appmon_ko): 번호 A-001 = 공식 id
    appmons = []
    for a in sorted(load(APPMON_FILE, {"appmons": []})["appmons"], key=lambda x: x["id"]):
        no = f"A-{a['id']:03d}"
        item = {"no": no, "kind": "appmon", "official": True, "name": a.get("name_ko") or no,
                "level": a.get("grade") or "불명", "app": a.get("app", ""), "attribute": a.get("attribute", ""),
                "url": a.get("url")}
        rel = [f"A-{r:03d}" for r in a.get("related", [])]
        if rel:
            item["evolution"] = {"related": rel}
        appmons.append(item)

    data = {
        "source": "digimon.net/reference_ko (기본 정보) + Digi-API (그림·더빙명)",
        "official_total": len(ref),
        "ex_total": len(unmatched),
        "appmon_total": len(appmons),
        "digimons": entries,
        "appmons": appmons,
    }

    # 4) 저장 (모두 계산이 끝난 뒤에만 씀)
    write_evo_buckets(evo_buckets)
    for target in OUT_FILES:
        write_json(target, data, separators=(",", ":"))
        print(f"저장: {target}")
    write_json(EX_FILE, dict(sorted(ex_ledger.items(), key=lambda kv: kv[1])), indent=1)

    lines = ["# 공식 도감 ↔ Digi-API 연결 결과\n\n",
             "자동 생성 파일입니다. 잘못 연결된 항목은 `data/official/api_map.json`에 `\"공식 디렉터리명\": \"Digi-API 이름\"`으로 지정하세요.\n\n"]
    labels = {"exact": "영문명 일치", "rule": "표기 규칙(X항체·2006·모드 등)", "fuzzy": "유사도 (확인 필요)", "manual": "수동 지정", "none": "연결 안 됨 (공식 전용)"}
    for k in ["fuzzy", "rule", "manual", "none", "exact"]:
        rows = report[k]
        lines.append(f"## {labels[k]}: {len(rows)}건\n\n")
        if k == "exact":
            lines.append("(목록 생략)\n\n")
            continue
        lines.append("| 번호 | 공식 이름 | 공식 영문 | Digi-API |\n|---|---|---|---|\n" + "\n".join(rows) + "\n\n")
    write_text(REPORT_FILE, "".join(lines))
    print("연결: " + ", ".join(f"{k} {len(v)}" for k, v in report.items()) + f" / EX {len(unmatched)}종")


if __name__ == "__main__":
    main()
