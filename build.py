"""salkka-web 정적 사이트 생성기.

data/pages/*.json → _site/<slug>/index.html, 홈, 방법 페이지, sitemap.xml, robots.txt, llms.txt
실행: python build.py  (필요: jinja2)
"""
import datetime as dt
import re
import json
import pathlib
import shutil
import sys

import markdown

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "_site"
BANNED = ["써보니", "써봤다", "써 봤", "써본", "내 기준", "우리 집 기준"]



# 12/22 우편함 383행(AI 인용 1차 데이터): 리뷰거름에서 옮겨 적은 note·reason 문장 중
# '나쁜 리뷰 N개 중 고장 M개'가 분명히 적힌 것만 뽑아 맨 위 한 줄로 보여 줘요(새 숫자 만들지 않음, 못 뽑으면 비움).
_FC_P = re.compile(r'(\d+)개 중 ([^()]{0,45}?)(약 )?(\d+)개\((\d+(?:\.\d+)?)%')
_FC_D = re.compile(r'(\d+)개 중 (약 )?(\d+)개(?![월일])')
def fail_count(text):
    for sent in re.split(r'(?<=[.!])\s', text or ""):
        if not re.search(r'고장|누수|불량|물 샘|작동 안|먹통', sent):
            continue
        m = _FC_P.search(sent)
        if m:
            n, k, pct = int(m.group(1)), int(m.group(4)), float(m.group(5))
            if 0 < n and k <= n and abs(k / n * 100 - pct) < 1.5:
                return {"n": n, "m": k, "approx": bool(m.group(3))}
        m = _FC_D.search(sent)
        if m:
            n, k = int(m.group(1)), int(m.group(3))
            if 0 < n and k <= n:
                return {"n": n, "m": k, "approx": bool(m.group(2))}
    return None

def fail_counts(p):
    out = []
    for s in p.get("survivors", []):
        c = fail_count(s.get("note"))
        if c: out.append(dict(c, name=s["name"], kept=True))
    for s in p.get("excluded", []):
        c = fail_count(s.get("reason"))
        if c: out.append(dict(c, name=s["name"], kept=False, hold=s.get("reason", "").startswith("보류")))
    return out

def banned_in(text):
    # '안내 기준'처럼 앞에 한글이 붙은 '내 기준'은 금지 표현이 아님
    import re as _re
    return [w for w in BANNED if (_re.search(r"(?<![가-힣])" + _re.escape(w), text) if w == "내 기준" else w in text)]
REQUIRED = ["slug", "keyword", "title", "h1", "summary", "as_of", "sample_size", "criteria", "survivors", "faq"]


def ko_date(s):
    d = dt.date.fromisoformat(s)
    return f"{d.year}년 {d.month}월 {d.day}일"


def check(page, path):
    errs = [f"{path.name}: '{k}' 없음" for k in REQUIRED if k not in page]
    text = json.dumps(page, ensure_ascii=False)
    errs += [f"{path.name}: 금지 표현 '{w}'" for w in banned_in(text)]
    for s in page.get("survivors", []):
        if s.get("image") and not s["image"].startswith("https://"):
            errs.append(f"{path.name}: 사진은 https 주소만 (쿠팡 파트너스 API productImage)")
        if s.get("link") and "coupang" not in s["link"]:
            errs.append(f"{path.name}: 쿠팡이 아닌 링크 {s['link']}")
    return errs


def _item(s):
    it = {"@type": "Product", "name": f"{s['name']} {s.get('model', '')}".strip()}
    if s.get("image"):
        it["image"] = s["image"]
    if s.get("price_won") and s.get("link"):
        it["offers"] = {"@type": "Offer", "price": s["price_won"], "priceCurrency": "KRW", "url": s["link"],
                        "availability": "https://schema.org/InStock"}
    return it


def jsonld_page(site, p, url):
    article = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": p["h1"],
        "description": p["summary"],
        "inLanguage": "ko-KR",
        "datePublished": p.get("published", p["as_of"]),
        "dateModified": p["updated"],
        "mainEntityOfPage": url,
        "author": {"@type": "Organization", "name": site["name"]},
        "publisher": {"@type": "Organization", "name": site["name"]},
        "temporalCoverage": p["as_of"],  # 12/20 우편함 348행: 후기를 확인한 날
        **({"citation": [{"@type": "CreativeWork", "name": r["title"], "url": r["url"]} for r in p["sources"]]} if p.get("sources") else {}),
    }
    items = {
        "@context": "https://schema.org",
        "@type": "ItemList",  # 12/16: Product·Offer는 빼요 — 우리는 파는 곳이 아니라서 구글이 '판매자 목록'(배송·반품 정책)으로 봄, 비교 페이지는 제품 리치 결과 대상도 아님
        "name": f"{p['keyword']} — " + ("가격대별 실사용 후기 비교" if p.get("kind") == "tiers" else "낮은 별점으로 거르고 남은 제품"),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1,
             "name": f"{s['name']} {s.get('model', '')}".strip(),
             **({"image": s["image"]} if s.get("image") else {}),
             "url": f"{url}#p{i + 1}",
             "description": f"{s['type']} · {s['price']} · {'' if p.get('kind') == 'tiers' else '나쁜 리뷰 '}{s['bad_ratio']} · {s['note']}"}
            for i, s in enumerate(p["survivors"])
        ],
    }
    faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": f["q"],
             "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
            for f in p["faq"]
        ],
    }
    return [json.dumps(x, ensure_ascii=False) for x in ((article, items, faq) if p["survivors"] else (article, faq))]


import re as _re_seo
_SAFE_SEO = _re_seo.compile("불꽃|스파크|감전|화재|불이 났|불탔|불붙|불 붙|그을림|타버림|탔다|타 있|녹음|녹아|녹았|누전|차단기|연기|터짐|전기가 (통|흐)|찌릿|따끔")


def seo_title_desc(p):
    """12/20 사용자 'ㄱㄱ': 사람들이 실제로 치는 말(추천·후기·단점)을 제목 앞에, 뒤엔 숫자.
    실제 검색어 첫 확인이 '난방텐트 후기'였음. 내용은 그대로라 키워드 끼워넣기 아님."""
    name = p.get("display_name") or _re_seo.sub(r"\s*(추천|비교)$", "", p["keyword"]).strip()
    p["name"] = name
    if p.get("kind") == "tiers":
        t = f"{name} 추천·실사용 후기 — 협찬 빼고 {p.get('review_n', '')}건 모아 비교 | 살까말까"
        d = f"{name} 실제로 {p.get('long_label') or '3개월~1년 쓴 후기'}만 모아 가격대별로 비교했어요. 고장 후기 수·AS·이런 집엔 이것까지."
        return t, d[:155]
    n, m = p.get("sample_size") or 0, len(p["survivors"])
    tail = f"{n}개 중 {m}개만 남은 이유" if m else f"{n}개 모두 뺀 이유"
    t = f"{name} 추천·후기 단점 — {tail} | 살까말까"
    safe = sum(1 for e in p.get("excluded", []) if _SAFE_SEO.search(e.get("reason", "")))
    parts = [f"{name} 많이 팔린 {n}개의 낮은 별점 후기를 세어 봤어요."]
    if m:
        best = p["survivors"][0]
        parts.append(f"남은 {m}개 중 추천은 {best['name']}(나쁜 리뷰 {str(best['bad_ratio']).split(' ')[0]}).")
    if safe:
        parts.append(f"불꽃·감전 같은 안전 후기가 나온 제품 {safe}개는 뺐어요.")
    parts.append("단점·고장 후기와 사기 전에 확인할 것까지.")
    return t, " ".join(parts)[:155]


def main():
    site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    base = site["base_url"].rstrip("/") + "/"
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    def _ieyo(w):  # 받침 있으면 '이에요', 없으면 '예요' (괄호·숫자 뒤는 앞 글자 기준)
        t = str(w).rstrip()
        base = t
        import re as _r
        base = _r.sub(r"\s*\([^)]*\)$", "", base) or t
        c = base[-1] if base else ""
        if "가" <= c <= "힣":
            return t + ("이에요" if (ord(c) - 0xAC00) % 28 else "예요")
        if c.isdigit():
            return t + ("이에요" if c in "013678" else "예요")
        return t + "이에요"
    env.filters["ieyo"] = _ieyo

    live_links = site.get("partners_registered", False)
    # 가격 최신화: data/prices.csv (link_code,price_won,date) — 노트북 파트너스 API가 만든 값을 13:37 작업이 복사
    import csv as _csv
    prices = {}
    pp = ROOT / "data" / "prices.csv"
    if pp.exists():
        for r in _csv.DictReader(pp.open(encoding="utf-8-sig")):
            if r.get("link_code") and r.get("price_won"):
                prices[r["link_code"]] = r
    pages, errs = [], []
    for path in sorted((ROOT / "data" / "pages").glob("*.json")):
        p = json.loads(path.read_text(encoding="utf-8"))
        if p.get("kind") == "tiers":  # 대형가전 L편: 가격대별 '이런 집엔 이것' (탈락/통과 없음)
            flat = []
            for t in p.get("tiers", []):
                for m in t.get("models", []):
                    m.setdefault("type", t["label"])
                    m.setdefault("bad_ratio", f"장기 후기 {m.get('long_n', 0)}건 중 고장 {m.get('fail_m', 0)}건")
                    m.setdefault("note", m.get("bad", ""))
                    flat.append(m)
            p["survivors"] = flat
            p.setdefault("excluded", [])
            p.setdefault("sample_size", len(flat))
            p.setdefault("picking_tip", "")
            p.setdefault("excluded_summary", "")
        errs += check(p, path)
        p.setdefault("updated", p["as_of"])
        for sv in p["survivors"]:  # 파트너스 사이트 등록 전에는 링크를 걸지 않음
            sv["link"] = f"https://link.coupang.com/a/{sv['link_code']}" if live_links and sv.get("link_code") else ""
            sv["shop"] = "coupang" if sv["link"] else ""
            pr = prices.get(sv.get("link_code", ""))
            if pr and sv["link"]:
                won = int(float(pr["price_won"]))
                sv["price_won"] = won
                sv["price"] = f"{won:,}원 ({ko_date(pr['date'])} 쿠팡)"
            if sv["link"] and sv.get("naver_link"):  # 둘 다 있으면 두 번째 버튼으로 네이버도
                nl = sv["naver_link"]
                sv["link2"] = nl if nl.startswith("https://") else "https://" + nl.removeprefix("http://")
                sv["shop2"] = "naver"
            if not sv["link"] and sv.get("naver_link"):  # 쿠팡에 없는 상품 = 네이버 쇼핑 커넥트(보이는 버튼만, 페이지에 수수료 고지)
                nl = sv["naver_link"]
                sv["link"] = nl if nl.startswith("https://") else "https://" + nl.removeprefix("http://")
                sv["link_label"] = sv.get("link_label") or "네이버에서 보기"
                sv["shop"] = "naver"
        shops = {x for s in p["survivors"] for x in (s.get("shop"), s.get("shop2")) if x}
        p["naver_only"] = shops == {"naver"}  # 12/24 허브 검수: 쿠팡 링크가 없는 페이지엔 맨 아래 쿠팡 문구를 뺌
        p["as_of_ko"], p["updated_ko"] = ko_date(p["as_of"]), ko_date(p["updated"])
        pages.append(p)
    if errs:
        print("\n".join(errs))
        sys.exit(1)
    pages.sort(key=lambda p: p["updated"], reverse=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "static").mkdir(parents=True)
    shutil.copy(ROOT / "static" / "style.css", OUT / "static" / "style.css")
    for f in (ROOT / "static" / "root").glob("*"):  # 검색엔진 소유권 확인 파일 등은 사이트 맨 위에
        if f.is_dir():
            shutil.copytree(f, OUT / f.name, dirs_exist_ok=True)
        else:
            shutil.copy(f, OUT / f.name)

    # 제품 사진을 우리 사이트에 저장해서 보여 줌(12/15: 폰 광고 차단이 ads-partners.coupang.com 그림을 막아 사진이 안 보였음)
    import hashlib, os, urllib.request
    imgdir = OUT / "img" / "p"
    imgdir.mkdir(parents=True, exist_ok=True)
    cache = ROOT / ".imgcache"
    cache.mkdir(exist_ok=True)
    fetch = os.environ.get("FETCH_IMAGES") == "1"
    for pg in pages:
        for sv in pg.get("survivors", []):
            u = sv.get("image") or ""
            if not u.startswith("https://"):
                continue
            name = hashlib.md5(u.encode()).hexdigest()[:16] + ".jpg"
            c = cache / name
            if not c.exists() and fetch:
                try:
                    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Referer": base})
                    data = urllib.request.urlopen(req, timeout=20).read()
                    if len(data) > 500:
                        c.write_bytes(data)
                except Exception as e:
                    print("사진 못 받음:", pg["slug"], e)
            if c.exists():
                shutil.copy(c, imgdir / name)
                sv["image_src"] = f"/img/p/{name}"
    css_v = hashlib.md5((ROOT / "static" / "style.css").read_bytes()).hexdigest()[:8]  # 캐시 무효화

    def render(tpl, dest, **ctx):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(env.get_template(tpl).render(site=site, css_v=css_v, **ctx), encoding="utf-8")

    # 모음(허브) 페이지: data/hubs.json — slugs(직접 고름) 또는 categories(분류로 자동)
    hubs = json.loads((ROOT / "data" / "hubs.json").read_text(encoding="utf-8"))
    by_slug = {p["slug"]: p for p in pages}
    for h in hubs:
        h["pages"] = [by_slug[s] for s in h.get("slugs", []) if s in by_slug] + \
                     [p for p in pages if p.get("category") in h.get("categories", []) and p["slug"] not in h.get("slugs", [])]
        for p in h["pages"]:
            p.setdefault("hubs", []).append(h)
    for p in pages:
        rel = []
        for h in p.get("hubs", []):
            rel += [q for q in h["pages"] if q is not p and q not in rel]
        p["related"] = rel[:6]
    for p in pages:
        url = f"{base}{p['slug']}/"
        t, d = seo_title_desc(p)
        d = p.get("seo_desc") or d
        t = p.get("seo_title") or t
        if p.get("kind") != "tiers":
            p["fail_counts"] = fail_counts(p)
        render("page.html", OUT / p["slug"] / "index.html", p=p, root="../", title=t,
               description=d, canonical=url, jsonld=jsonld_page(site, p, url))
    hubs = [h for h in hubs if h["pages"]]  # 페이지 없는 모음(예: 대형가전 첫 편 전)은 숨김
    for h in hubs:
        url = f"{base}c/{h['slug']}/"
        il = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": h["h1"],
                         "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{base}{p['slug']}/", "name": p["keyword"]}
                                             for i, p in enumerate(h["pages"])]}, ensure_ascii=False)
        render("hub.html", OUT / "c" / h["slug"] / "index.html", hub=h, root="../../", title=h["title"],
               description=h["intro"][:150], canonical=url, jsonld=[il])
    # A vs B 페이지 (data/vs.json — 이미 있는 비교 페이지의 남은 두 제품만 씀)
    vss = []
    vp = ROOT / "data" / "vs.json"
    for v in (json.loads(vp.read_text(encoding="utf-8")) if vp.exists() else []):
        pg = by_slug.get(v["page"])
        if not pg or pg.get("kind") == "tiers" or len(pg["survivors"]) <= max(v["a"], v["b"]):
            continue
        v["p"], v["A"], v["B"] = pg, pg["survivors"][v["a"]], pg["survivors"][v["b"]]
        v["shops"] = [x for x in (v["A"].get("shop"), v["B"].get("shop"), v["A"].get("shop2"), v["B"].get("shop2")) if x]
        url = f"{base}{v['slug']}/"
        names = (v["A"]["name"], v["B"]["name"])
        v["faq"] = [f for f in pg.get("faq", []) if any(n.split()[0] in f["q"] + f["a"] for n in names)][:4] or pg.get("faq", [])[:3]
        faq = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": v["q"], "acceptedAnswer": {"@type": "Answer",
             "text": pg["picking_tip"].replace("고르는 기준 (구매자 평가로 보면): ", "")}}] + [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in v["faq"]]},
            ensure_ascii=False)
        render("vs.html", OUT / v["slug"] / "index.html", v=v, root="../", title=f"{v['q']} — 낮은 별점으로 거르고 남은 두 제품 비교",
               description=pg["picking_tip"][:150], canonical=url, jsonld=[faq])
        vss.append(v)
    # 통계 페이지 (/stats/): 비교 페이지 숫자를 자동 집계
    import re as _re2
    SAFE = _re2.compile("불꽃|스파크|감전|화재|불이 났|불탔|불붙|불 붙|그을림|타버림|탔다|타 있|녹음|녹아|녹았|누전|차단기|연기|터짐|전기가 (통|흐)|찌릿|따끔")
    NOT_SAFE = _re2.compile("초코|만에 녹\\)")
    def _is_safe(r):
        return bool(SAFE.search(r)) and not NOT_SAFE.search(r)
    cats = {}
    for pg in pages:
        if pg.get("kind") == "tiers":
            pg["_safety"] = 0
            continue
        n = pg.get("sample_size") or 0
        sf = sum(1 for e in pg["excluded"] if _is_safe(e["reason"]))
        pg["_safety"] = sf
        c = cats.setdefault(pg["category"], {"name": pg["category"], "total": 0, "survived": 0, "safety": 0})
        c["total"] += n; c["survived"] += len(pg["survivors"]); c["safety"] += sf
    for c in cats.values():
        c["rate"] = round(c["survived"] * 100 / c["total"]) if c["total"] else 0
    tot = sum(c["total"] for c in cats.values()); sv_ = sum(c["survived"] for c in cats.values())
    st = {"pages": len(pages), "total": tot, "survived": sv_, "rate": round(sv_ * 100 / tot) if tot else 0,
          "excluded": sum(len(p["excluded"]) for p in pages), "safety": sum(p["_safety"] for p in pages),
          "by_cat": sorted(cats.values(), key=lambda c: -c["total"]),
          "top_safety": sorted([{"slug": p["slug"], "keyword": p["keyword"], "excl": len(p["excluded"]), "safety": p["_safety"]}
                                for p in pages if p["_safety"]], key=lambda x: -x["safety"])[:8]}
    render("stats.html", OUT / "stats" / "index.html", st=st, today_ko=ko_date(dt.date.today().isoformat()), root="../",
           title=f"많이 팔린 제품 {tot}개, 낮은 별점으로 거르면 몇 개가 남을까 — 살까말까 통계",
           description=f"판매 상위 {tot}개 중 {sv_}개만 남았어요. 분야별 남은 비율과 안전 후기로 뺀 제품 수", canonical=f"{base}stats/", jsonld=[])
    winter = next((h for h in hubs if h["slug"] == "winter"), None)
    season = [q for q in (winter["pages"] if winter else []) if q["survivors"]][:6]
    recent = sorted(pages, key=lambda q: q.get("updated", ""), reverse=True)[:6]
    heat = [q for q in pages if q.get("category") in ("겨울가전",) or any(k in q["keyword"] for k in ("히터", "매트", "전기요", "온풍", "방석", "난로"))][:8]
    render("tool_heating.html", OUT / "tools" / "heating-cost" / "index.html", heat=heat, today_ko=ko_date(dt.date.today().isoformat()), root="../../",
           title="난방기구 전기요금 계산기 — 하루 몇 시간 켜면 한 달 얼마? | 살까말까",
           description="소비전력·하루 사용 시간·평소 사용량을 넣으면 한전 누진 요금으로 한 달에 더 나오는 전기요금을 계산해요.",
           canonical=f"{base}tools/heating-cost/", jsonld=[json.dumps({"@context": "https://schema.org", "@type": "WebApplication", "name": "난방기구 전기요금 계산기", "applicationCategory": "UtilitiesApplication", "operatingSystem": "Web", "url": f"{base}tools/heating-cost/", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"}}, ensure_ascii=False)])
    render("index.html", OUT / "index.html", pages=pages, hubs=hubs, vss=vss, st=st, season=season, recent=recent, stays_n=(len((ROOT / "data" / "stays.csv").read_text(encoding="utf-8-sig").strip().splitlines()) - 1) if (ROOT / "data" / "stays.csv").exists() else 0, root="", title=f"{site['name']} — {site['tagline']}",
           description=site["tagline"], canonical=base, jsonld=[])
    # 숙소 비교(풍덩 sites/숙소.csv 사본 = data/stays.csv)
    import csv
    sp = ROOT / "data" / "stays.csv"
    stays = list(csv.DictReader(sp.open(encoding="utf-8-sig"))) if sp.exists() else []
    if stays:
        import re as _re
        for st in stays:
            st["link"] = st["링크(pdweb)"]
            st["img"] = (ROOT / "static" / "root" / "img" / "stays" / f"{st['번호']}.jpg").exists()
            nums = [float(x) for x in _re.findall(r"(\d+(?:\.\d+)?)만원", st["확인한 가격"])]
            st["min_price"] = min(nums) if nums else 999
            st["price_short"] = f"{st['min_price']:g}만원부터, {st['가격 날짜·조건'].split(' ')[0]} 기준"
        stays.sort(key=lambda x: x["min_price"])
        cheapest = stays[0]
        roten = [st["이름"] for st in stays if "노천탕" in st["핵심 시설"]]
        last = max(st["확인 날짜"] for st in stays)
        url = f"{base}stays/"
        ld = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": "겨울 노천탕·스파 숙소 비교",
                         "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": st["이름"]} for i, st in enumerate(stays)]},
                        ensure_ascii=False)
        bad = banned_in(json.dumps(stays, ensure_ascii=False))
        if bad:
            sys.exit(f"stays.csv: 금지 표현 {bad}")
        render("stays.html", OUT / "stays" / "index.html", stays=stays, cheapest=cheapest, rotenburo=roten,
               last_checked_ko=ko_date(last), root="../", canonical=url, jsonld=[ld],
               title=f"겨울 노천탕·스파 숙소 비교 — 객실에서 따뜻한 물놀이 {len(stays)}곳",
               description=f"겨울에도 객실 노천탕·스파·개인풀이 되는 펜션·호텔 {len(stays)}곳의 가격(확인 날짜 표시)·시설·주의점 비교")
    render("method.html", OUT / "method" / "index.html", root="../", title=f"거르는 방법 — {site['name']}",
           description="많이 팔린 제품을 낮은 별점 리뷰로 거르는 방법", canonical=f"{base}method/", jsonld=[])

    # 실험실 글 (data/lab/*.md, 맨 위 --- 사이 key: value)
    posts = []
    for path in sorted((ROOT / "data" / "lab").glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        _, head, body = raw.split("---", 2)
        meta = {}
        for line in head.strip().splitlines():
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
        text = json.dumps(meta, ensure_ascii=False) + body
        bad = banned_in(text)
        if bad:
            sys.exit(f"{path.name}: 금지 표현 {bad}")
        meta["html"] = markdown.markdown(body, extensions=["tables"])
        meta["date_ko"] = ko_date(meta["date"])
        posts.append(meta)
    posts.sort(key=lambda p: p["date"], reverse=True)
    for p in posts:
        url = f"{base}lab/{p['slug']}/"
        art = json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": p["title"],
                          "description": p["summary"], "datePublished": p["date"], "inLanguage": "ko-KR",
                          "author": {"@type": "Organization", "name": site["name"]}, "mainEntityOfPage": url},
                         ensure_ascii=False)
        render("lab_post.html", OUT / "lab" / p["slug"] / "index.html", post=p, root="../../", title=p["title"],
               description=p["summary"][:150], canonical=url, jsonld=[art])
    render("lab_index.html", OUT / "lab" / "index.html", posts=posts, root="../",
           title=f"살까말까 실험실 — AI 검색 인용 실험 기록", description="상품 비교 사이트가 AI 답변에 인용되기까지의 과정을 숫자로 기록",
           canonical=f"{base}lab/", jsonld=[])
    render("ai_check.html", OUT / "ai-check" / "index.html", root="../", form_url=site["ai_check_form"],
           title="무료 AI 노출 진단 (셀러 베타) — 살까말까", description="내 상품이 ChatGPT 답변에 나오는지 무료로 확인해 드려요",
           canonical=f"{base}ai-check/", jsonld=[])

    today = dt.date.today().isoformat()
    urls = ([(base, today), (f"{base}method/", today)] + ([(f"{base}stays/", today)] if stays else []) + [ (f"{base}lab/", today), (f"{base}ai-check/", today)]
            + [(f"{base}c/{h['slug']}/", today) for h in hubs] + [(f"{base}stats/", today)]
            + [(f"{base}{v['slug']}/", today) for v in vss]
            + [(f"{base}tools/heating-cost/", dt.date.today().isoformat())] + [(f"{base}{p['slug']}/", p["updated"]) for p in pages]
            + [(f"{base}lab/{p['slug']}/", p["date"]) for p in posts])
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls)
        + "</urlset>\n", encoding="utf-8")
    # AI 검색·답변용 크롤러를 명시적으로 허용
    bots = ["*", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "Google-Extended", "Googlebot",
            "PerplexityBot", "ClaudeBot", "Claude-SearchBot", "Bingbot", "Yeti"]
    (OUT / "robots.txt").write_text(
        "".join(f"User-agent: {b}\nAllow: /\n\n" for b in bots) + f"Sitemap: {base}sitemap.xml\n", encoding="utf-8")
    (OUT / "llms.txt").write_text(
        f"# {site['name']}\n\n> {site['tagline']}. 직접 써 보지 않고, 쿠팡 판매 상위 제품의 낮은 별점 리뷰를 읽어 "
        "안전 문제·잦은 고장 후기가 있는 제품을 뺀 뒤 남은 제품을 비교합니다.\n\n## 비교 페이지\n\n"
        + "".join(f"- [{p['keyword']}]({base}{p['slug']}/): {p['summary'][:120]}\n" for p in pages)
        + (f"\n## 숙소\n\n- [겨울 노천탕·스파 숙소 비교]({base}stays/)\n" if stays else "")
        + "\n## 둘 중 뭐가 나아요\n\n" + "".join(f"- [{v['q']}]({base}{v['slug']}/)\n" for v in vss)
        + f"\n## 통계\n\n- [많이 팔린 제품 중 몇 개가 남았나]({base}stats/)\n"
        + "\n## 모음\n\n" + "".join(f"- [{h['h1']}]({base}c/{h['slug']}/)\n" for h in hubs)
        + f"\n## 방법\n\n- [거르는 방법]({base}method/)\n"
        + "\n## 실험실 (AI 검색 인용 실험 기록)\n\n" + "".join(f"- [{p['title']}]({base}lab/{p['slug']}/)\n" for p in posts),
        encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    # 구조화 데이터 검사: JSON-LD가 하나라도 깨지면 배포 실패(12/15 구글 파싱 오류 재발 방지)
    import re as _re3
    broken = []
    for f in OUT.rglob("*.html"):
        for m in _re3.finditer(r'<script type="application/ld\+json">(.*?)</script>', f.read_text(encoding="utf-8"), _re3.S):
            try:
                json.loads(m.group(1))
            except Exception as e:
                broken.append(f"{f.relative_to(OUT)}: {e}")
    if broken:
        raise SystemExit("JSON-LD 깨짐:\n" + "\n".join(broken[:20]))
    print(f"built {len(pages)} pages, {len(posts)} lab posts → {OUT}")


if __name__ == "__main__":
    main()
