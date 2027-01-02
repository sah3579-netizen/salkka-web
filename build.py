"""salkka-web 정적 사이트 생성기.

data/pages/*.json → _site/<slug>/index.html, 홈, 방법 페이지, sitemap.xml, robots.txt, llms.txt
실행: python build.py  (필요: jinja2)
"""
import datetime as dt
import hashlib
import html
import re
import json
import pathlib
import shutil
import sys

import markdown

from jinja2 import Environment, FileSystemLoader, select_autoescape

import rule

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "_site"
BANNED = ["써보니", "써봤다", "써 봤", "써본", "내 기준", "우리 집 기준"]



# 12/22 우편함 383행(AI 인용 1차 데이터): 리뷰거름에서 옮겨 적은 note·reason 문장 중
# '나쁜 리뷰 N개 중 고장 M개'가 분명히 적힌 것만 뽑아 맨 위 한 줄로 보여 줘요(새 숫자 만들지 않음, 못 뽑으면 비움).
_FC_P = re.compile(r'(\d+)개 중 ([^()]{0,45}?)(약 )?(\d+)개\((\d+(?:\.\d+)?)%')
_FC_D = re.compile(r'(\d+)개 중 (약 )?(\d+)개(?![월일])')
VS_GOOGLE_OFF = True  # 'A vs B' 쪽을 구글 검색과 사이트맵에서 뺌(1/1). 사람과 빙·AI 검색은 그대로 봄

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


def org(site):
    """누가 만든 글인지. 12/24: 이름이 같은 다른 사이트(살까말까.com)가 있어 주소와 블로그를 같이 적음"""
    base = site["base_url"].rstrip("/") + "/"
    return {"@type": "Organization", "@id": base + "#org", "name": site["name"], "alternateName": base.split("//")[1].strip("/"),
            "url": base, "sameAs": [site.get("blog") or "https://blog.naver.com/sch731"]}


def cites(p):
    """근거로 쓴 글과 공공기관 시험"""
    got = {r["url"]: r["title"] for r in p.get("sources", [])}
    if p.get("official_test"):
        got.setdefault(p["official_test"]["source"]["url"], p["official_test"]["source"]["title"])
    return [{"@type": "CreativeWork", "name": v, "url": k} for k, v in got.items()]


def jsonld_page(site, p, url):
    article = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": p["h1"],
        "description": p.get("desc") or p["summary"],  # 값 이야기가 없는 설명글(값은 매일 바뀜)
        "inLanguage": "ko-KR",
        "datePublished": p.get("published", p["as_of"]),
        "dateModified": p["updated"],
        "mainEntityOfPage": url,
        "author": org(site),
        "publisher": org(site),
        "temporalCoverage": p["as_of"],  # 12/20 우편함 348행: 후기를 확인한 날
        **({"citation": cites(p)} if cites(p) else {}),
    }
    items = {
        "@context": "https://schema.org",
        "@type": "ItemList",  # 12/16: Product·Offer는 빼요 — 우리는 파는 곳이 아니라서 구글이 '판매자 목록'(배송·반품 정책)으로 봄, 비교 페이지는 제품 리치 결과 대상도 아님
        "name": f"{p.get('label') or p['keyword']} — " + ("가격대별 실사용 후기 비교" if p.get("kind") == "tiers" else "낮은 별점으로 거르고 남은 제품"),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1,
             "name": f"{s['name']} {s.get('model', '')}".strip(),
             **({"image": s["image"]} if s.get("image") else {}),
             "url": f"{url}#p{i + 1}",
             "description": " · ".join(x for x in (kind_of(s), s["price"], ("" if p.get("kind") == "tiers" or not s.get("bad_ratio") else "나쁜 리뷰 ") + (s.get("bad_ratio") or ""), ". ".join(s["note"]) if isinstance(s.get("note"), list) else s.get("note")) if x)}
            for i, s in enumerate(p["sel"] if p.get("joined") else p["survivors"])  # 결론에 보이는 제품과 같게(12/29)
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
    if p.get("thumb"):
        article["image"] = [site["base_url"].rstrip("/") + p["thumb"]]
    trail = [("살까말까", site["base_url"].rstrip("/") + "/")]
    if p.get("hubs"):
        trail.append((p["hubs"][0].get("crumb") or p.get("category", ""), f"{site['base_url'].rstrip('/')}/c/{p['hubs'][0]['slug']}/"))
    trail.append((p.get("name") or p["keyword"], url))
    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": a, "item": b} for i, (a, b) in enumerate(trail)]}
    return [json.dumps(x, ensure_ascii=False) for x in ((article, crumb, items, faq) if p["survivors"] else (article, crumb, faq))]


import re as _re_seo
_SAFE_RE = _re_seo.compile("불꽃|스파크|감전|화재|불이 났|불탔|불붙|불 붙|그을림|타버림|탔다|타 있|녹음|녹아|녹았|누전|차단기|연기|전기가 (통|흐)|찌릿|따끔")
_NOT_SAFE_RE = _re_seo.compile("초코|만에 녹\\)")  # 초콜릿이 녹은 것, 녹슨 것은 안전 후기가 아님


NO_POWER = {"advent-calendar", "auto-drain-cover", "cat-house", "christmas-wreath", "crampons", "dish-drying-mat", "door-draft-stopper", "folding-bathtub", "floor-noise-mat", "ice-melt",
            "mens-winter-boots", "needle-threader", "rust-remover", "snow-chain", "toe-warmer", "toilet-cleaner", "toothbrush-cup", "trash-bag-holder", "windshield-frost-cover"}  # 전기가 없는 물건(새 페이지면 여기 더함)


def safe_words(p):
    """안전 후기가 0건일 때 무엇이 없었는지. 전기가 없는 물건에 '불꽃·감전'이라고 쓰지 않게(12/24 다시 검수)"""
    c = " ".join(x for x in p.get("criteria", []) if "안전" in x)
    if "이물" in c:
        return "이물·곰팡이"
    return "다치거나 위험했다는" if p["slug"] in NO_POWER else "불꽃·감전"


def is_safety(reason):
    """뺀 이유가 불·전기 안전 후기인지. '터짐'은 솜·지퍼·체인에도 쓰여서 세지 않음(12/24)"""
    return bool(_SAFE_RE.search(reason or "")) and not _NOT_SAFE_RE.search(reason or "")


def yeyo(w):
    """이에요/예요. 괄호·퍼센트로 끝나면 '예요'"""
    c = (w or " ")[-1]
    return "이에요" if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else "예요"


def src_words(p):
    s = p.get("source_label") or ""
    if "네이버" in s and "쿠팡" in s:
        return "쿠팡·네이버에서 많이 팔린"
    return "네이버에서 후기 많은" if "네이버" in s else "쿠팡에서 많이 팔린"


def seo_title_desc(p):
    """검색에 뜨는 제목과 설명글. 12/20 사용자 'ㄱㄱ': 사람들이 실제로 치는 말(추천·후기·단점)을 앞에, 뒤엔 숫자.
    12/24 다시 검수: 추천 페이지와 비교 페이지 제목이 겹치지 않게, 설명글은 답(남은 제품)부터."""
    name = p.get("display_name") or _re_seo.sub(r"\s*(추천|비교)$", "", p["keyword"]).strip()
    p["name"] = name
    if p.get("kind") == "tiers":
        t = f"{name} 추천·실사용 후기 — 협찬 빼고 {p.get('review_n', '')}건 모아 비교 | 살까말까"
        short = "·".join(re.sub(r"\s*\(.*?\)", "", x["name"]) for x in p["survivors"][:3])
        return t, f"{short} 실사용 후기 {p.get('review_n', '')}건 비교. 고장·수리 후기 수와 AS 비용, 어떤 집에 맞는지까지."[:155]
    n, m = p.get("sample_size") or 0, len(p["survivors"])
    word = p.get("title_word") or ("비교" if p["keyword"].endswith("비교") else "추천")
    tail = f"{n}개 모두 뺀 이유" if not m else f"{n}개 모두 남은 이유" if m == n else f"{n}개 중 {m}개만 남은 이유"
    t = f"{name} {word}·후기 단점 — {tail} | 살까말까"

    def one(s, first):
        r = _re_seo.search(r"\d+(?:\.\d+)?%", str(s["bad_ratio"]).split("(")[0])
        return s["name"] + (f"({'나쁜 후기 ' if first else ''}{r.group(0)})" if r else "")
    picks = ", ".join(one(s, i == 0) for i, s in enumerate(p["survivors"][:2]))
    safe = p.get("safe_n") or sum(1 for e in p.get("excluded", []) if is_safety(e.get("reason")))
    read = f" {p['read_n']}개" if p.get("read_n") else ""
    if not m:
        parts = [f"{name} {n}개를 모두 뺐어요.", f"{src_words(p)} {n}개의 낮은 별점 후기{read}를 읽었더니 안전·고장 후기가 많았어요."]
    elif m == n:
        parts = [f"{name} {n}개가 모두 남았어요: {picks}.", f"{src_words(p)} 제품의 낮은 별점 후기를 읽었어요."]
    else:
        parts = [f"{name} {n}개 중 남은 건 {picks}" + (" 하나예요." if m == 1 else yeyo(picks) + "." if m == 2 else f" 등 {m}개예요."),
                 f"{src_words(p)} {n}개의 낮은 별점 후기{read}를 읽고 골랐어요."]
    if safe and m:
        parts.append(f"불꽃·감전 같은 안전 후기가 나온 {safe}개는 뺐어요.")
    parts.append("뺀 이유와 사기 전에 확인할 것까지." if n > m else "사기 전에 확인할 것까지.")
    d = parts[0]
    for x in parts[1:]:
        if len(d) + 1 + len(x) <= 155:
            d += " " + x
    return t, d[:155]


def pick_related(pages, by_slug, k=6):
    """이어서 볼 비교 고르기: 같은 제품군 → 같이 찾는 제품군 → 같은 모음에서 링크를 가장 적게 받은 페이지.
    목록에서 바로 뒤 페이지부터 돌려 골라서, 모든 페이지가 안쪽 링크를 고르게 받아요(12/24: 29쪽이 0개였음)."""
    f = ROOT / "data" / "related.json"
    R = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    got = {p["slug"]: 0 for p in pages}

    def after(g, s):
        i = g.index(s)
        return [x for x in g[i + 1:] + g[:i] if x in by_slug]
    for p in pages:
        s, out = p["slug"], []
        for g in R.get("close", []):
            if s in g:
                out += [x for x in after(g, s) if x not in out]
        out = out[:3]
        rounds = [after(g, s) for g in R.get("wide", []) if s in g]
        for i in range(max([len(r) for r in rounds] or [0])):
            for r in rounds:
                if i < len(r) and r[i] not in out and len(out) < k:
                    out.append(r[i])
        for x in out:
            got[x] += 1
        p["related"] = out
    for p in pages:  # 모자라면 같은 모음에서 채움
        pool = [q["slug"] for h in p.get("hubs", []) for q in h["pages"] if q is not p and q["slug"] not in p["related"]]
        for x in sorted(dict.fromkeys(pool), key=lambda x: got[x]):
            if len(p["related"]) >= k:
                break
            p["related"].append(x)
            got[x] += 1
        p["related"] = [by_slug[x] for x in p["related"]]


def usable_vs(by_slug):
    """남은 두 제품이 그대로 있는 A vs B만"""
    f, out = ROOT / "data" / "vs.json", []
    for v in (json.loads(f.read_text(encoding="utf-8")) if f.exists() else []):
        pg = by_slug.get(v["page"])
        pa, pb = by_slug.get(v.get("a_page", v["page"])), by_slug.get(v.get("b_page", v["page"]))
        if not pg or not pa or not pb or pg.get("kind") == "tiers" or len(pa["survivors"]) <= v["a"] or len(pb["survivors"]) <= v["b"]:
            print("vs 건너뜀(남은 제품이 바뀜):", v["slug"])
            continue
        v["p"], v["A"], v["B"] = pg, pa["survivors"][v["a"]], pb["survivors"][v["b"]]
        v["mixed"] = pb if pb is not pg else pa if pa is not pg else None
        out.append(v)
    return out


def sentences(t):
    """한 덩어리 문장을 읽기 쉬운 줄로 나눔(내용은 그대로)"""
    t = re.sub(r"(?<=[가-힣)’”'] \d)\. (?=[가-힣‘“'])", "개. ", (t or "").strip())  # '앞 터짐 1. 정사이즈…'처럼 개수로 끝나는 문장도 나눔
    parts = re.split(r"(?<=[가-힣)\]’”'\"%])\.\s+", t)
    return [x.strip().rstrip(".") for x in parts if x.strip()]


def _img_size(path):
    """사진 크기(폭, 높이). Pillow가 없어도 되게 JPEG·PNG 머리글을 직접 읽음"""
    b = pathlib.Path(path).read_bytes()
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    i = 2
    while b[:2] == b"\xff\xd8" and i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        if m == 0xFF or m == 0x01 or 0xD0 <= m <= 0xD9:
            i += 1 if m == 0xFF else 2
            continue
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return 0, 0


def shrink(data):
    """받아 온 원본 사진(2MB까지 있음)을 720px·200KB 아래로. Pillow가 없으면 그대로"""
    try:
        import io
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((720, 720), Image.LANCZOS)
        for q in (82, 72, 62):
            b = io.BytesIO()
            im.save(b, "JPEG", quality=q, optimize=True, progressive=True)
            if b.tell() < 190 * 1024:
                break
        return b.getvalue()
    except Exception as e:
        print("사진 줄이기 못 함:", e)
        return data


def clarify(t):
    """'고장 24%'처럼 분모가 빠진 말을 '나쁜 후기 중 고장 24%'로(전체의 24%로 읽히지 않게)"""
    return re.sub(r"(?<!중 )(?<!중 약 )(고장(?:·누수|·불량|·에러|·마감)?)(?: 후기)? ((?:약 )?\d+(?:\.\d+)?%)", r"나쁜 후기 중 \1 \2", t or "")


def dress(p, s):
    """제품 하나를 화면에 보여 줄 모양으로(새 사실은 만들지 않음)"""
    m = re.match(r"^\s*([^()]+?)\s*(?:\((.*)\))?\s*$", s.get("price", ""))
    short, extra = (m.group(1), m.group(2) or "") if m else (s.get("price", ""), "")
    where = "네이버" if "네이버" in extra or s.get("shop") == "naver" or (not s.get("shop") and "네이버" in (p.get("source_label") or "")) else "쿠팡"
    ship = extra if "배송" in extra or "포함" in extra else ""
    s["price_short"] = short + (f" + {ship}" if "따로" in ship else "")
    s["price_date"] = f"{extra} 확인" if re.search(r"\d{4}년", extra) else f"{ship + ' · ' if ship and '따로' not in ship else ''}{p['as_of_ko']} {where} 확인"
    if p.get("kind") == "tiers":
        s["num_short"] = f"{s.get('pool') or '후기'} {s.get('long_n')}건 중 고장 {s.get('fail_m')}건"
        s["good_list"] = s["good"] if isinstance(s.get("good"), list) else sentences(s.get("good"))
        s["bad_list"] = s["bad"] if isinstance(s.get("bad"), list) else sentences(s.get("bad"))
    else:
        s["num_short"] = "나쁜 후기 " + re.split(r"\s*\(", str(s.get("bad_ratio", "")))[0].strip()
        s["good_list"] = s["good"] if isinstance(s.get("good"), list) else sentences(s.get("good"))
        bad = list(s["bad"]) if isinstance(s.get("bad"), list) else sentences(s.get("note"))
        bad = [re.sub(r"^아쉬운 점: ", "", x) for x in bad]
        if bad and bad[0].startswith("주의:") and not s.get("caution"):  # 안전 후기 1건은 빨간 줄로
            s["caution"] = bad.pop(0)[3:].strip()
        if s.get("caution"):
            s["caution_short"] = re.sub(r"\s*\([^)]*\)", "", s["caution"]).strip()
            if len(s["caution_short"]) > 45:  # 결론 카드에는 첫 문장만
                s["caution_short"] = re.split(r"(?<=[요다])\. ", s["caution_short"])[0]
        plus = []  # '고장 0건' 같은 줄은 아쉬운 점이 아니라 좋은 점이라 옮김
        for x in list(bad):
            m = re.match(r"^((?:심각|안전|고장|불·|화상|떨어짐|안 마름|한쪽)[^,]{0,40}?)\s*(?:후기\s*)?(?:는\s*)?0[건개](\s*\(.*\))?$", x)
            if m:
                bad.remove(x)
                sw = safe_words(p)
                k = m.group(1).replace("심각 안전", sw).replace("심각 후기", sw).replace("심각", sw).strip()
                z = re.search(r"(?:은|는)? 읽은 나쁜 (?:리뷰|후기) (\d+개) 중$", k)
                k = re.sub(r"(?:은|는)? 읽은 나쁜 (?:리뷰|후기) \d+개 중$|\s*후기$", "", k).replace(" 같은 안전", "")
                y = re.search(r"\((글 있는) 나쁜 리뷰 (\d+개) 중\)", m.group(2) or "")
                where = f"읽은 나쁜 후기 {z.group(1)}에" if z else f"글이 있는 나쁜 후기 {y.group(2)}에" if y else "읽은 나쁜 후기에"
                told = " ".join(g for g in s["good_list"] if re.search(r"(이야기|후기)[가는]? (없었|0건)", g))  # 위에 이미 쓴 말은 다시 안 씀
                parts = [w for w in re.split(r"·(?=안전)", k) if not (re.match(r"고장|누수", w) and re.search(r"고장|끊어짐|불량", told)) and not (w == "안전" and "안전" in told)]
                row = next((r for r in p.get("table", []) if r.get("i") == p["survivors"].index(s)), {})
                if parts and all(re.sub(r"(음|짐|림|름)$", "", w)[:3] in told for w in "·".join(parts).split("·")):
                    parts = []  # '떨어졌다는 후기가 없었어요'처럼 이미 쓴 말
                # 나쁜 후기가 0개거나 글이 하나도 없으면 '읽은 나쁜 후기에 …이 없었어요'라고 쓰지 않음
                if parts and bad_count(row) != 0 and not re.search(r"글(이|도)? ?없", row.get("fs") or ""):
                    k = "·".join(parts)
                    k = sw if k == "안전" else k
                    if plus and plus[-1].startswith(where + " ") and "다는" not in k and "다는" not in plus[-1]:  # 두 줄을 한 줄로
                        plus[-1] = plus[-1].replace(" 이야기가 없었어요", f"·{k} 이야기가 없었어요")
                    else:
                        plus.append(f"{where} {k} 이야기가 없었어요")
        have = " ".join(s["good_list"])
        s["good_list"] = s["good_list"] + [x for x in plus if x not in have]
        # 바로 위 숫자 줄과 똑같은 말만 되풀이하는 줄은 뺌(12/24 허브: 같은 숫자가 여러 번 나오면 넘기고 싶다)
        same = [x for x in s["good_list"] if re.fullmatch(r"(?:나쁜 후기가|1~2점이|고장 후기가)[^.]*\d[\d,]*개 중 \d[\d,]*개[^.]*(?:예요|이에요)", x)]
        if len(s["good_list"]) > len(same):
            s["good_list"] = [x for x in s["good_list"] if x not in same]
        r = next((r for r in p.get("table", []) if r.get("i") == p["survivors"].index(s)), None)
        b = bad_count(r) if r else None  # 나쁜 후기가 10개가 안 되면 꼭 밝힘
        if b and b < 10 and not re.search(r"표본|근거", " ".join(bad)):
            bad.append(f"나쁜 후기가 {b}개뿐이라 표본이 적어요")
        s["bad_list"] = bad


SMALL = "나쁜 후기가 10개가 안 되는 제품은 ‘표본이 적다’고 밝힘"


def bad_count(r):
    """비교표 한 줄에서 나쁜 후기 개수 ('469개 중 22개' → 22)"""
    m = re.search(r"\d[\d,]*개 중 (?:약 )?(?:1~2점 )?(\d[\d,]*)개", r.get("bs") or "")
    return int(m.group(1).replace(",", "")) if m else None


def stays_count():
    """첫 화면에 적는 숙소 수: stays_extra.json에서 skip인 곳은 빼고 셈"""
    import csv
    sp, ep = ROOT / "data" / "stays.csv", ROOT / "data" / "stays_extra.json"
    if not sp.exists():
        return 0
    extra = json.loads(ep.read_text(encoding="utf-8")) if ep.exists() else {}
    return sum(1 for r in csv.DictReader(sp.open(encoding="utf-8-sig")) if not extra.get(r["번호"], {}).get("skip"))


def kind_of(s):
    """종류 이름에서 값('4만 원대')을 뺌 — 값은 매일 바뀌니까"""
    t = [x.strip() for x in str(s.get("type", "")).split("·")]
    return " · ".join(x for x in t if x and not re.fullmatch(r"\d+(?:만|천)(?: \d천)? 원대", x)) or s["name"]


def metric_note(p):
    """비교표 아래 설명: 1,000개당 값을 어떻게 셈했나(12/25 새 기준)"""
    w = re.sub(r"^(?:그중|1,000개당) ", "", p["table_head"][2])
    rk = [(r, k) for r, k in ((r, rule.per1k(r)) for r in p.get("table", []) if "n" in r) if k]
    ks = [k for _, k in rk]
    t = f"‘1,000개당 {w}’은 {w} 후기 수를 전체 후기 1,000개 기준으로 바꾼 값이고, 2개를 넘으면 빼요."
    grown = any(k["grow"] and r.get("src") == "n" for r, k in rk)
    rough = any(not k["grow"] and k["text"].startswith("약 ") for r, k in rk)  # 다 읽었지만 고장인지 애매한 글이 있어 어림으로 센 것
    if grown and rough:
        t += " ‘약’은 센 수가 어림이거나, 나쁜 후기를 다 읽지 않아 읽은 비율만큼 늘려 셈한 값이에요."
    elif grown:
        t += " ‘약’은 나쁜 후기를 다 읽지 않아 읽은 비율만큼 늘려 셈한 값이라 실제보다 클 수 있어요."
    elif rough:
        t += f" ‘약’은 {w}인지 애매한 글이 있어 어림으로 센 값이에요."
    c = [k for r, k in rk if k["grow"] and r.get("src") != "n"]
    if any("~" in k["text"] for k in c):
        x = next(k["text"] for k in c if "~" in k["text"])
        t += f" ‘{x}’처럼 적은 것은 나쁜 후기를 다 읽지 못한 제품이에요. 앞은 읽은 것만, 뒤는 안 읽은 것까지 같은 비율로 본 값이에요."
    if any("이상" in k["text"] for k in c):
        t += " ‘이상’은 읽은 것만 센 값이에요." + (" 나머지에 따라 2개를 넘을 수도 있으면 보류했어요." if any(k["hold"] for k in c) else "")
    if any(k["fail"] == 1 and k["rate"] > rule.LIMIT for k in ks):
        t += " 1건뿐이면 이 기준으로는 빼지 않아요."
    return t + " 실제 고장률은 아니에요."


def hour(h):
    return f"{round(h * 60)}분" if h < 1 else f"{h:g}시간"


def table_rows(p):
    """data의 table(본 제품 모두)을 화면 표로. 남은 제품 가격은 최신 값을 씀"""
    out = []
    for r in p.get("table", []):
        i = r.get("i")
        price = p["survivors"][i]["price_short"] if i is not None and i < len(p["survivors"]) else r.get("p", "")
        k = None if p.get("metric") == "share" else rule.per1k(r)  # 12/25: 고장은 후기 1,000개당 개수로
        cells = r.get("c") or [[r.get("b", "-"), r.get("bs", "")], [k["text"], rule.sub(r)] if k else [r.get("f", "-"), r.get("fs", "")], [r.get("v") or ("✅ 남음" if i is not None else "❌ 뺌"), r.get("vs", "")]]
        if i is not None and i < len(p["survivors"]):
            p["survivors"][i]["cells"] = cells
        out.append({"n": r["n"], "p": price, "c": cells, "keep": i is not None and not r.get("wait")})  # wait: 후기는 통과했지만 아직 권하지 않는 것(인증 확인 전 등)
    return out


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
        rule.mark(p)  # 줄마다 쿠팡·네이버 표시(다 못 읽었을 때 셈하는 법이 달라요)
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
        if len(p.get("sources", [])) > 12:  # 긴 목록은 접어 둠
            p["sources_fold"] = True
        for sv in p["survivors"]:  # 파트너스 사이트 등록 전에는 링크를 걸지 않음
            sv["link"] = f"https://link.coupang.com/a/{sv['link_code']}" if live_links and sv.get("link_code") else ""
            sv["shop"] = "coupang" if sv["link"] else ""
            pr = prices.get(sv.get("link_code", ""))
            if pr and sv["link"] and not sv.get("price_keep"):  # price_keep: 파트너스 값이 어느 옵션인지 몰라 상품 페이지에서 본 값을 씀
                won = int(float(pr["price_won"]))
                b0 = next((r.get("p", "") for r in p.get("table", []) if r.get("i") == p["survivors"].index(sv)), "")
                b0 = int(re.sub(r"\D", "", b0)) if re.fullmatch(r"[\d,]+원", b0) else 0
                if b0 and not 0.55 <= won / b0 <= 1.7:
                    print(f"가격 안 씀: {p['slug']} {sv['name']} {b0:,}원 → {won:,}원 (다른 옵션일 수 있음)")
                    continue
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
        p["shops"] = sorted(shops)
        p["as_of_ko"], p["updated_ko"] = ko_date(p["as_of"]), ko_date(p["updated"])
        for sv in p["survivors"]:
            dress(p, sv)
        p["picking_tip"] = clarify(p.get("picking_tip"))
        if p.get("read_n"):  # '후기 N개를 읽고'는 표에서 다시 더함(표를 고치면 같이 바뀌게)
            p["read_n"] = sum(int(m.group(1).replace(",", "")) for r in p.get("table", []) for m in [re.search(r"(\d[\d,]*)개 중 (?:약 )?\d", r.get("fs") or "")] if m) - p.get("read_less", 0)  # read_less: 읽지 않고 검색으로만 확인한 수
        if p["slug"] in NO_POWER:  # 전기가 없는 물건은 기준 줄도 알맞은 말로
            p["criteria"] = [re.sub(r"^불꽃·스파크(?:·발화·감전)?·녹음 같은 심각한 안전 후기", "다치거나 위험했다는 심각한 안전 후기", c) for c in p["criteria"]]
        if p.get("kind") != "tiers" and not p.get("single") and SMALL not in p["criteria"]:
            if any(0 < (bad_count(r) or 0) < 10 for r in p.get("table", [])):
                p["criteria"].append(SMALL)
        for e in p.get("excluded", []):
            e["reason"] = clarify(e["reason"])
        for q in p.get("quotes", []):
            q["why"] = clarify(q["why"])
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
            ph = sv.get("photo")
            if ph:
                if not (imgdir / ph).exists():
                    sys.exit(f"{pg['slug']}: 사진 파일 없음 static/root/img/p/{ph}")
                sv["image_src"] = f"/img/p/{ph}"
                sv["image"] = f"{base}img/p/{ph}"
                sv["img_w"], sv["img_h"] = _img_size(imgdir / ph)
                continue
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
                        c.write_bytes(shrink(data))
                except Exception as e:
                    print("사진 못 받음:", pg["slug"], e)
            if c.exists():
                shutil.copy(c, imgdir / name)
                sv["image_src"] = f"/img/p/{name}"
                sv["image"] = f"{base}img/p/{name}"
                sv["img_w"], sv["img_h"] = _img_size(c)
    css_v = hashlib.md5((ROOT / "static" / "style.css").read_bytes()).hexdigest()[:8]  # 캐시 무효화

    def render(tpl, dest, **ctx):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(env.get_template(tpl).render(site=site, css_v=css_v, **ctx), encoding="utf-8")

    # 모음(허브) 페이지: data/hubs.json — slugs(직접 고름) 또는 categories(분류로 자동)
    hubs = json.loads((ROOT / "data" / "hubs.json").read_text(encoding="utf-8"))
    by_slug = {p["slug"]: p for p in pages}
    # 합친 쪽(merged_into, 사용자 1/2 12:02): 자료는 그대로 두고 쪽은 따로 열지 않음. 표·남은 제품·고른 질문이 본래 쪽 아래에 들어가고 옛 주소는 본래 쪽으로 넘어감
    kids = [p for p in pages if p.get("merged_into")]
    pages = [p for p in pages if not p.get("merged_into")]
    live = {p["slug"]: p for p in pages}
    for p in kids:
        if p["merged_into"] not in live:
            sys.exit(f"{p['slug']}: 합칠 쪽 {p['merged_into']}이 없어요")
    for p in pages:
        p["href"] = f"{p['slug']}/"
        mine = [k for k in kids if k["merged_into"] == p["slug"]]
        p["kids"] = sorted(mine, key=lambda k: k["merge"].get("order", 9))
        for k in mine:
            k["href"], k["home"] = f"{p['slug']}/#m-{k['slug']}", p
        if mine:
            p["updated"] = max([p["updated"]] + [k["updated"] for k in mine])
            p["updated_ko"] = ko_date(p["updated"])
    for h in hubs:
        h["pages"] = [live[s] for s in h.get("slugs", []) if s in live] + \
                     [p for p in pages if p.get("category") in h.get("categories", []) and p["slug"] not in h.get("slugs", [])]
        for p in h["pages"]:
            p.setdefault("hubs", []).append(h)
    pick_related(pages, live)
    for k in kids:
        k["hubs"], k["related"] = k["home"].get("hubs", []), k["home"]["related"]
    vs_all = usable_vs(by_slug)
    for p in kids + pages:
        mine = {p["slug"]} | {k["slug"] for k in p.get("kids", [])}
        p["vs_links"] = [v for v in vs_all if mine & {v["page"], v.get("a_page"), v.get("b_page")}][:4]
        seo_title_desc(p)  # name(짧은 이름)을 먼저 채움
        cmp_ = p["keyword"].endswith("비교") or p.get("title_word") == "비교"
        own = p.get("kind") == "tiers" or p.get("single") or p["keyword"].endswith("후기")
        p["label"] = p.get("label") or (p["keyword"] if own else f"{p['name']} {'비교' if cmp_ else '추천'}")  # 링크 글자
        p["short"] = p["name"] + (" 비교" if cmp_ and not own else " 후기" if p.get("single") else "")  # 첫 화면 카드
        n_, m_ = p.get("sample_size") or 0, len(p["survivors"])
        p["count_line"] = (f"실사용 후기 {p.get('review_n')}건 비교" if p.get("kind") == "tiers" else "나쁜 후기를 모두 읽음" if p.get("single")
                           else f"{n_}개를 모두 뺌" if not m_ else f"{n_}개 모두 남음" if m_ == n_ else f"{n_}개 중 <b>{m_}개</b> 남음")
        many = 1 + sum(1 for k in p.get("kids", []) if not k.get("single"))
        if many > 1:
            p["count_line"] = f"비교 {many}개를 한곳에 모음"
        th = next((x["image_src"] for x in p["survivors"] if x.get("image_src")), "")
        if p.get("card_line") and p.get("alts"):  # 모두 뺐지만 다른 쪽 제품을 먼저 권하는 쪽(식기세척기): 카드도 그 제품으로
            a_ = p["alts"][0]
            th = by_slug[a_["page"]]["survivors"][a_["i"]].get("image_src", "")
            p["count_line"] = p["card_line"]
        p["thumb"] = th
    for p in kids + pages:  # 다른 쪽 제품을 결론에 같이 놓을 때 그 제품의 표 줄을 빌려 쓰려고 먼저 만들어 둠
        table_rows(p)
    for p in kids + pages:  # 합친 쪽을 먼저 셈해 두고 본래 쪽을 그림
        url = f"{base}{p['slug']}/"
        t, d = seo_title_desc(p)
        d = p.get("seo_desc") or d
        if p.get("official_test"):  # 12/24: AI 답변이 고른 글은 공공기관 시험 결과를 담고 있었음
            p["test_org"] = "한국소비자연맹" if "소비자연맹" in p["official_test"]["source"]["title"] else "한국소비자원"
            extra, last = " " + (p["official_test"].get("tail") or f"{p['test_org']} 시험 결과도 있어요."), "뺀 이유와 사기 전에 확인할 것까지."
            if len(d) + len(extra) <= 155:
                d += extra
            elif d.endswith(last):
                d = d[:-len(last)] + "뺀 이유까지." + extra if len(d) - len(last) + 7 + len(extra) <= 155 else d
            elif "불꽃·감전 같은" in d.split(". ")[-1]:
                d = ". ".join(d.split(". ")[:-1]) + "." + extra
        t = p.get("seo_title") or t
        p["desc"] = d
        p["sel"] = [s for s in p["survivors"] if s.get("pick") is not False]  # 먼저 볼 제품. pick이 false면 '이것도 기준은 통과했어요'에 짧게
        p["more"] = [s for s in p["survivors"] if s.get("pick") is False]
        ds = sorted({tuple(map(int, m.groups())) for s in p["more"] for m in [re.search(r"(\d{4})년 (\d+)월 (\d+)일", s.get("price_date") or "")] if m})  # 짧은 목록 가격을 확인한 날
        dk = [f"{y}년 {m}월 {d}일" for y, m, d in ds]
        p["more_when"] = f"가격은 {dk[0]} 값이에요." if len(dk) == 1 else f"가격은 {dk[0]}~{dk[-1][6:]}에 확인한 값이에요." if dk else ""
        for i, s in enumerate(p["survivors"]):
            s["no"] = i + 1
        if not p["survivors"]:  # 모두 뺀 페이지: 다른 페이지에서 남은 제품을 대신 보여 줌
            p["sel"] = []
            for a in p.get("alts", []):
                q = by_slug.get(a["page"])
                if q and len(q["survivors"]) > a["i"]:
                    p["sel"].append(dict(q["survivors"][a["i"]], who=a["who"], from_page=q, **({"card_num": a["card"]} if a.get("card") else {})))
            p["shops"] = sorted({x for x in (y for z in p["sel"] for y in (z.get("shop"), z.get("shop2"))) if x})
            p["naver_only"] = p["shops"] == ["naver"]
        p["also_sel"] = []
        for a in p.get("also", []):  # 같은 기준으로 다른 페이지에서 남은 제품
            q = by_slug.get(a["page"])
            if not p["survivors"] and any(x["page"] == a["page"] and x["i"] == a["i"] for x in p.get("alts", [])):
                continue  # 위에서 대신 볼 제품으로 이미 보여 준 것
            if q and len(q["survivors"]) > a["i"]:
                z = dict(q["survivors"][a["i"]], who=a["who"], from_page=q)
                if a.get("card"):
                    z["card_num"] = a["card"]
                if a.get("good"):  # 다른 쪽에서만 맞는 말('남은 셋 중 가장 싸요' 등)을 이 쪽에 맞게 바꿔 적음
                    z["good_list"] = a["good"]
                if a.get("bad"):
                    z["bad_list"] = a["bad"]
                if a.get("coupang"):  # 같은 모델이 쿠팡 비교에도 있으면 쿠팡 버튼을 앞에 더함 [쪽, i]
                    c_ = by_slug[a["coupang"][0]]["survivors"][a["coupang"][1]]
                    if c_.get("shop") == "coupang" and z.get("shop") == "naver":
                        z.update(link2=z["link"], shop2="naver", link=c_["link"], shop="coupang")
                if a.get("sel"):  # 결론에서 같이 권하는 다른 쪽 제품(before: 앞, after: 뒤)
                    p["joined"] = True
                    k = sum(1 for x in p["sel"] if x.get("_b")) if a["sel"] == "before" else len(p["sel"])
                    p["sel"].insert(k, dict(z, _b=a["sel"] == "before"))
                else:
                    p["also_sel"].append(z)
        p["shops"] = sorted({x for x in list(p["shops"]) + [y for z in p["sel"] for y in (z.get("shop"), z.get("shop2"))] if x})
        p["shops"] = sorted({x for x in list(p["shops"]) + [y for z in p["also_sel"] for y in (z.get("shop"), z.get("shop2"))] if x})
        p["naver_only"] = p["shops"] == ["naver"]
        n = p.get("sample_size") or 0
        read = f" {p['read_n']}개" if p.get("read_n") else ""
        if p.get("how"):
            p["how_line"] = p["how"]
        elif p.get("kind") == "tiers":
            p["how_line"] = f"협찬 글을 빼고 실제 사용 후기 {p.get('review_n')}건을 모아 비교했어요"
        else:
            p["how_line"] = f"{src_words(p)} {n}개의 낮은 별점 후기{read}를 읽고 걸렀어요"
        # 위쪽 상자: 고른 제품 줄에 이미 있는 이름·값·비율은 되풀이하지 않고 나머지 문장만
        rest = [x for x in sentences(p["summary"]) if not re.search(r"남았어요$|남겼어요$|예요$.*남", x)]
        p["brief"] = ". ".join(rest) + "." if rest and p["survivors"] else p["summary"]
        p["table_head"] = p.get("table_head") or ["제품 · 가격", "나쁜 후기", "1,000개당 고장", "결과"]
        rows = table_rows(p)
        for r in p.get("table", []):  # 남은 제품 카드에도 같은 고장 숫자를 한 줄로
            if r.get("i") is not None and r.get("fs") and r["i"] < len(p["survivors"]):
                w = re.sub(r"^(?:그중|1,000개당) ", "", p["table_head"][2])
                k = None if p.get("metric") == "share" else rule.per1k(r)
                if k and k["fail"]:
                    line = f"{w} 후기는 <b>1건뿐</b>이에요 ({rule.sub(r)})" if k["one"] else f"{w} 후기는 1,000개당 <b>{k['text']}</b> ({rule.sub(r)})"
                elif k:
                    line = f"{w} 후기 <b>0개</b> ({rule.sub(r)})" if k["read"] else ""
                else:
                    line = f"나쁜 후기 중 {w} <b>{r['f']}</b> ({r['fs']})" if r["f"] != "-" else f"나쁜 후기에 글이 없어 {w}은 세지 못했어요" if re.search(r"글(이|도)? ?없", r["fs"]) else ""
                p["survivors"][r["i"]]["fail_line"] = line
        note = metric_note(p) if p.get("table") else ""
        w = re.sub(r"^(?:그중|1,000개당) ", "", p["table_head"][2])
        p["metric_w"] = f"{w} 수는" if w == "고장" else f"‘{w}’ 개수는"
        drop = [r for r in p.get("table", []) if r.get("i") is None]
        if len(drop) == len(p.get("excluded", [])) and p.get("metric") != "share":  # 뺀 이유 옆에 고장 수를 자동으로(표와 늘 같게)
            w = re.sub(r"^(?:그중|1,000개당) ", "", p["table_head"][2])
            for r, e in zip(drop, p["excluded"]):
                k = rule.per1k(r)
                e["k1"] = f"{w} 1,000개당 {k['text']}" if k and k["over"] else ""
                m = re.search(r"([\d.]+)\s*%", str(e.get("bad_ratio") or ""))
                e["why"] = "" if e["k1"] or (m and float(m[1]) > 3) else r.get("chip") or r.get("vs", "")  # 왜 뺐는지 한마디(안전 후기 2건, 별점 쏠림…)
                e["b3"] = bool(m and float(m[1]) > 3)  # 3%를 넘은 것은 고장이 많아도 같이 빨갛게
                e["soft"] = str(r.get("v", "")).startswith("➖")  # 보류·안 고름은 빨간색으로 보이지 않게
        for r in p.get("table", []):
            if r.get("i") is not None and r["i"] < len(p["survivors"]) and p.get("metric") != "share":
                k = rule.per1k(r)
                p["survivors"][r["i"]]["k1"] = f"{re.sub(r'^(?:그중|1,000개당) ', '', p['table_head'][2])} " + ("0개" if not k["fail"] else "1건뿐" if k["one"] else f"1,000개당 {k['text']}") if k else ""
        p["table"] = rows
        p["join_rows"] = [{"n": s["name"], "p": s["price_short"], "c": s["cells"], "from": s["from_page"]} for s in p["sel"] if p.get("joined") and s.get("from_page") and s.get("cells") and s["from_page"].get("merged_into") != p["slug"]]
        p["table_note"] = p.get("table_note") or f"{p['as_of_ko']} 확인 · 나쁜 후기는 {'쿠팡 별점 ‘나쁨’과 네이버 별점 1~2점' if '쿠팡' in (p.get('source_label') or '') else '별점 1~2점' if '네이버' in (p.get('source_label') or '') else '쿠팡 별점 ‘나쁨’'}이고, {'뺀 제품 ' if p.get('excluded') else ''}가격은 그날 값이에요. {note}" + (' ' + p['table_extra'] if p.get('table_extra') else '')
        for w in p.get("power", []):  # 전기요금: 1kWh 약 260원(200~400kWh 구간, 2026년 4분기, 부가세·기금 포함)
            k = w["w"] * w["h"] * 30 / 1000
            won = round(k * 260 / 100) * 100
            p.setdefault("upkeep", []).insert(0, f"{w['name'] if re.search(r'[0-9]W', w['name']) else w['name'] + '(' + format(w['w'], ',') + 'W)'}{'을' if '가' <= w['name'][-1] <= '힣' and re.search(r'[0-9]W', w['name']) and (ord(w['name'][-1]) - 44032) % 28 else '를'} 하루 {hour(w['h'])} 쓰면 한 달 약 {round(k, 1):g}kWh, 전기요금은 약 {won:,}원 더 나와요")
        if p.get("joined"):  # 결론에서 뺀 제품 사진이 대표 그림이 되지 않게
            p["thumb"] = next((x["image_src"] for x in p["sel"] if x.get("image_src")), p["thumb"])
        if p.get("merged_into"):
            continue
        for k in p["kids"]:
            shown = {(s["from_page"]["slug"], s["name"]) for s in p["sel"] if s.get("from_page")}
            models = {s["model"] for s in p["sel"] if s.get("model")}  # 같은 모델은 위에서 이미 보여 줌
            k["rest"] = [] if k.get("single") else [s for s in k["survivors"] if (k["slug"], s["name"]) not in shown and s.get("model") not in models]
            k["up"] = len(k["survivors"]) - len(k["rest"])
            p["faq"] = p["faq"] + [k["faq"][i] for i in k["merge"].get("faq", [])]
            p["shops"] = sorted(set(p["shops"]) | {x for s in k["rest"] for x in (s.get("shop"), s.get("shop2")) if x})
        p["naver_only"] = p["shops"] == ["naver"]
        og = p["thumb"] or next((x["image_src"] for x in p["sel"] if x.get("image_src")), "") or "/img/og.png"
        render("page.html", OUT / p["slug"] / "index.html", p=p, root="../", title=t, og_image=base.rstrip("/") + og,
               description=d, canonical=url, jsonld=jsonld_page(site, p, url))
    hubs = [h for h in hubs if h["pages"]]  # 페이지 없는 모음(예: 대형가전 첫 편 전)은 숨김
    for h in hubs:
        url = f"{base}c/{h['slug']}/"
        il = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": h["h1"],
                         "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{base}{p['slug']}/", "name": p["label"]}
                                             for i, p in enumerate(h["pages"])]}, ensure_ascii=False)
        render("hub.html", OUT / "c" / h["slug"] / "index.html", hub=h, root="../../", title=h["title"],
               description=h["intro"][:150], canonical=url, jsonld=[il])
    # A vs B 페이지 (data/vs.json — 이미 있는 비교 페이지의 남은 두 제품만 씀)
    vss = []
    for v in vs_all:
        pg = v["p"]
        v["tip"] = v.get("tip") or pg["picking_tip"].replace("고르는 기준 (구매자 평가로 보면): ", "")
        v["rows"] = []
        ca, cb = v["A"].get("cells"), v["B"].get("cells")
        if ca and cb and len(ca) == 3 == len(cb):
            v["rows"] = [{"h": pg["table_head"][k], "c": [ca[k - 1], cb[k - 1]]} for k in (1, 2)]
        v["shops"] = [x for x in (v["A"].get("shop"), v["B"].get("shop"), v["A"].get("shop2"), v["B"].get("shop2")) if x]
        url = f"{base}{v['slug']}/"
        names = (v["A"]["name"], v["B"]["name"])
        v["faq"] = [f for f in pg.get("faq", []) if any(n.split()[0] in f["q"] + f["a"] for n in names)][:4] or pg.get("faq", [])[:3]
        faq = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": v["q"], "acceptedAnswer": {"@type": "Answer",
             "text": v["tip"]}}] + [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in v["faq"]]},
            ensure_ascii=False)
        # google_off: 본래 비교 쪽과 글이 80% 가까이 같아 구글 검색에서만 뺌(사용자 1/1 12:06 '그러자'). 되돌리려면 False
        render("vs.html", OUT / v["slug"] / "index.html", v=v, google_off=VS_GOOGLE_OFF, root="../", title=f"{v['q']} — 낮은 별점으로 거르고 남은 두 제품 비교",
               description=v["tip"][:150], canonical=url, jsonld=[faq], og_image=base.rstrip("/") + (v["A"].get("image_src") or v["B"].get("image_src") or "/img/og.png"))
        vss.append(v)
    # 통계 페이지 (/stats/): 비교 페이지 숫자를 자동 집계
    cats = {}
    for pg in kids + pages:
        if pg.get("kind") == "tiers":
            pg["_safety"] = 0
            continue
        n = pg.get("sample_size") or 0
        sf = sum(1 for e in pg["excluded"] if is_safety(e["reason"]))
        pg["_safety"] = sf
        c = cats.setdefault(pg["category"], {"name": pg["category"], "total": 0, "survived": 0, "safety": 0})
        c["total"] += n; c["survived"] += len(pg["survivors"]); c["safety"] += sf
    for c in cats.values():
        c["rate"] = round(c["survived"] * 100 / c["total"]) if c["total"] else 0
    tot = sum(c["total"] for c in cats.values()); sv_ = sum(c["survived"] for c in cats.values())
    seen, dup = set(), 0  # 모델 번호가 같은데 다른 페이지에도 나온 제품
    for pg in kids + pages:
        if pg.get("kind") == "tiers":
            continue
        mine = set()
        for x in pg["survivors"] + pg["excluded"]:
            m = re.search(r"[A-Z]{1,5}-?[A-Z0-9]{0,4}-?\d{2,5}[A-Z0-9]*", x.get("model") or x["name"])
            if m:
                mine.add(re.sub(r"[\s-]", "", m.group(0)))
        dup += len(mine & seen)
        seen |= mine
    st = {"pages": len(pages), "total": tot, "dup": dup, "survived": sv_, "rate": round(sv_ * 100 / tot) if tot else 0,
          "excluded": tot - sv_, "safety": sum(p["_safety"] for p in kids + pages),
          "by_cat": sorted(cats.values(), key=lambda c: -c["total"]),
          "top_safety": sorted([{"href": p["href"], "keyword": p["keyword"], "excl": len(p["excluded"]), "safety": p["_safety"]}
                                for p in kids + pages if p["_safety"]], key=lambda x: -x["safety"])[:8]}
    render("stats.html", OUT / "stats" / "index.html", st=st, today_ko=ko_date(dt.date.today().isoformat()), root="../",
           title=f"인기 제품 {tot}개, 낮은 별점으로 거르면 몇 개가 남을까 — 살까말까 통계",
           description=f"쿠팡에서 많이 팔리거나 네이버에서 후기가 많은 제품 {tot}개 중 {sv_}개({st['rate']}%)만 남았어요. 분야별 남은 비율과 안전 후기로 뺀 제품 수까지.", canonical=f"{base}stats/", jsonld=[])
    winter = next((h for h in hubs if h["slug"] == "winter"), None)
    season = [q for q in (winter["pages"] if winter else []) if q["survivors"]][:6]
    recent = sorted([q for q in pages if q["thumb"]], key=lambda q: q.get("as_of", ""), reverse=True)[:6]  # 새로 조사한 순
    heat = [by_slug[s] for s in ("water-heating-mat", "electric-heater", "heater-vs-fan-heater", "bathroom-heater", "office-foot-heater",
                                  "electric-seat-cushion", "carbon-mat", "water-heating-mat-compare", "heating-tent") if s in live][:8]
    render("tool_heating.html", OUT / "tools" / "heating-cost" / "index.html", heat=heat, checked_ko=ko_date(site.get("page_dates", {}).get("heating-cost", "2026-12-15")), root="../../",
           title="난방기구 전기요금 계산기 — 하루 몇 시간 켜면 한 달 얼마? | 살까말까",
           description="소비전력·하루 사용 시간·평소 사용량을 넣으면 한전 누진 요금으로 한 달에 더 나오는 전기요금을 계산해요.",
           canonical=f"{base}tools/heating-cost/", jsonld=[json.dumps({"@context": "https://schema.org", "@type": "WebApplication", "name": "난방기구 전기요금 계산기", "applicationCategory": "UtilitiesApplication", "operatingSystem": "Web", "url": f"{base}tools/heating-cost/", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"}}, ensure_ascii=False)])
    groups, shown = [], {q["slug"] for q in recent}
    now = dt.date.today()
    late = set() if now.month == 11 or (now.month == 12 and now.day < 25) else {"advent-calendar", "christmas-tree", "wall-christmas-tree", "christmas-wreath"}  # 크리스마스가 지나면 첫 화면에서 뒤로
    for h in hubs:  # 첫 화면: 모음마다 사진 카드 6개
        rest = [q for q in h["pages"] if q["slug"] not in shown and q["thumb"] and not q.get("single")]
        rest.sort(key=lambda q: q["slug"] in late)
        g = rest[:6]
        shown |= {q["slug"] for q in g}
        groups.append({"slug": h["slug"], "title": h.get("crumb") or h["h1"].split(",")[0], "pages": g, "total": len(h["pages"])})
    render("index.html", OUT / "index.html", pages=pages, hubs=hubs, vss=vss, st=st, season=season, recent=recent, groups=groups, stays_n=stays_count(), root="", title=f"{site['name']} — {site['tagline']}",
           description=f"쿠팡과 네이버에서 많이 팔린 제품의 낮은 별점 후기를 읽고 고장·안전 후기가 많은 제품을 뺐어요. 난방텐트·가습기·온수매트·로봇청소기 등 {len(pages)}가지 비교에 한국소비자원 시험 결과도 같이 정리했어요.",
           canonical=base, jsonld=[json.dumps({"@context": "https://schema.org", "@graph": [org(site), {"@type": "WebSite", "@id": base + "#site", "name": site["name"], "alternateName": base.split("//")[1].strip("/"),
                                               "url": base, "inLanguage": "ko-KR", "description": site["tagline"], "publisher": {"@id": base + "#org"}}]}, ensure_ascii=False)])
    # 숙소 비교(풍덩 sites/숙소.csv 사본 = data/stays.csv)
    import csv
    sp = ROOT / "data" / "stays.csv"
    stays = list(csv.DictReader(sp.open(encoding="utf-8-sig"))) if sp.exists() else []
    if stays:
        import re as _re
        note_f = ROOT / "data" / "stays_extra.json"  # 우리가 덧붙이는 말(번호: photo 사진이 어느 시설인지, note 알아 둘 점, kind 묶음 고침). stays.csv는 풍덩이 관리해 고치지 않음
        extra = json.loads(note_f.read_text(encoding="utf-8")) if note_f.exists() else {}
        stays = [st for st in stays if not extra.get(st["번호"], {}).get("skip")]  # skip: 숙소 안에 온천·온수풀이 없는 곳은 이 비교에 넣지 않음
        for st in stays:
            st["link"] = st["링크(pdweb)"]
            st["img"] = (ROOT / "static" / "root" / "img" / "stays" / f"{st['번호']}.jpg").exists()
            ex = extra.get(st["번호"], {})
            st["imgnote"], st["ournote"] = ex.get("photo", "") if st["img"] else "", ex.get("note", "")
            st["확인한 가격"] = _re.sub(r"(\d+)만 ?(\d)천 ?원", r"\1.\2만원", st["확인한 가격"])  # '13만2천원' → '13.2만원'(값을 못 읽어 999로 셈하던 것)
            nums = [float(x) for x in _re.findall(r"(\d+(?:\.\d+)?)만원", st["확인한 가격"])]
            st["min_price"] = min(nums) if nums else 999
            st["price_short"] = f"{st['min_price']:g}만원부터, {st['가격 날짜·조건'].split(' ')[0]} 기준"
        stays.sort(key=lambda x: x["min_price"])
        cheapest = stays[0]
        # 노천탕이 '객실 안'인지 '숙소 안 공용'인지 나눔(12/24: 공용 온천 호텔 4곳을 객실 노천탕이라고 적고 있었음)
        for st in stays:
            w = st["핵심 시설"]
            st["kind"] = ("roten" if _re.search(r"객실[^,]{0,12}노천탕|노천탕 객실", w)
                          else "room" if _re.search(r"제트스파|스파룸|자쿠지|월풀|히노끼|개인풀|객실[^,]{0,8}스파|객실 욕조", w) else "public")
            st["kind"] = extra.get(st["번호"], {}).get("kind", st["kind"])  # 값이 욕조 없는 방 값이면 '같이 쓰는 곳'으로
            st["onsen_room"] = bool(_re.search(r"욕조[^,]{0,14}온천수", w))
            st["onsen_public"] = bool(_re.search(r"노천온천탕|대온천탕|대온천장|온천장|온천사우나|스파월드|스파밸리|솔샘온천", w))
            # 물놀이가 되는 방의 값: '노천탕 없는 객실'·일반실 값을 가장 싼 값으로 쓰지 않음
            seg = [x.strip() for x in st["확인한 가격"].split(" / ")]
            want = extra.get(st["번호"], {}).get("want") or {"roten": r"노천탕 객실", "room": r"스파|히노끼|개인풀"}.get(st["kind"])  # want: 탕이 있는 방 이름(글에서 못 고를 때)
            use = [x for x in seg if want and _re.search(want, x) and "없는" not in x] or seg

            def _w(x):
                m = _re.search(r"(\d+(?:\.\d+)?)만원", x)
                return float(m.group(1)) if m else 999
            best = min(use, key=_w)
            if st["kind"] == "public":  # 물놀이가 들어 있는 값이 있으면 그 값으로(방만 되는 값을 보여 주지 않음)
                best = min([x for x in seg if _re.search(r"(아쿠아나|온천|온수풀)[^/]*포함", x)] or [best], key=_w)
            st["water_price"] = _w(best)
            st["water_room"] = _re.sub(r"\(.*?\)|~", "", best).strip()
            # 물을 쓰려면 따로 내는 돈(12/24 허브: 포항 7.9만원에 온수 1회 3만원이 빠져 노천탕까지 되는 줄 앎)
            note, fee, st["water_extra"] = st["단점·주의"], 0, ""
            m = _re.search(r"온수 1회 (\d+(?:\.\d+)?)만원", note)
            if st["kind"] == "roten" and m and "없는" not in best:
                fee, st["water_extra"] = float(m.group(1)), f"온수 1회 {m.group(1)}만원"
            elif st["kind"] == "public" and "포함" not in best:
                m = _re.search(r"별도 ?(?:요금)?\((?:투숙객|성인)[^0-9]{0,8}(\d[\d,]*)(만|천)?원", note)
                if m:
                    won = int(m.group(1).replace(",", "")) * {"만": 10000, "천": 1000}.get(m.group(2), 1)
                    fee, st["water_extra"] = won * 2 / 10000, f"온천 한 사람 {won:,}원"
            won = extra.get(st["번호"], {}).get("fee")  # 글에서 못 읽는 따로 내는 온천 요금(한 사람, 원)
            if won:
                fee, st["water_extra"] = won * 2 / 10000, f"온천 한 사람 {won:,}원"
            st["water_total"] = st["water_price"] + fee  # 두 사람이 물놀이까지 할 때 값
        kinds = [("roten", "객실 안에 노천탕이 있는 곳", "방에서 바로 나가 쓰는 노천탕이에요. 온수 요금이 따로 붙는 곳이 많아요."),
                 ("room", "객실 안에 스파·개인풀·온천수 욕조가 있는 곳", "방 안에서 우리끼리만 써요. 스파룸은 일부 객실에만 있는 곳이 있으니 예약할 때 방 이름을 확인하세요."),
                 ("public", "숙소 안 온천·온수풀을 같이 쓰는 곳", "다른 손님과 함께 쓰는 온천탕이나 풀이에요. 이용료가 따로인 곳이 많아요.")]
        sgroups = [{"key": k, "title": a, "note": b, "items": [st for st in stays if st["kind"] == k]} for k, a, b in kinds]
        sgroups = [g for g in sgroups if g["items"]]
        who = {"roten": "방에서 노천탕을 쓰려면", "room": "방 안 스파·온천 욕조를 쓰려면", "public": "온천탕·온수풀을 같이 쓰려면"}
        for g in sgroups:
            g["items"].sort(key=lambda x: x["water_total"])
            g["who"], g["pick"] = who[g["key"]], g["items"][0]
        cnt = {g["key"]: len(g["items"]) for g in sgroups}
        roten = [st["이름"] for st in stays if st["kind"] == "roten"]
        last = max(st["확인 날짜"] for st in stays)
        url = f"{base}stays/"
        ld = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": "겨울 노천탕·스파 숙소 비교",
                         "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": st["이름"]} for i, st in enumerate(stays)]},
                        ensure_ascii=False)
        bad = banned_in(json.dumps(stays, ensure_ascii=False))
        if bad:
            sys.exit(f"stays.csv: 금지 표현 {bad}")
        render("stays.html", OUT / "stays" / "index.html", stays=stays, sgroups=sgroups, cnt=cnt, cheapest=cheapest, rotenburo=roten,
               roten_yeyo=yeyo(roten[-1]) if roten else "", onsen_room=[st["이름"] for st in stays if st["onsen_room"]],
               onsen_public=[st["이름"] for st in stays if st["onsen_public"]], yeyo=yeyo,
               last_checked_ko=ko_date(last), root="../", canonical=url, jsonld=[ld],
               title=f"겨울 노천탕·스파 숙소 비교 — 객실 노천탕 {cnt.get('roten', 0)}곳, 객실 스파 {cnt.get('room', 0)}곳, 온천·온수풀 {cnt.get('public', 0)}곳",
               description=f"겨울에도 따뜻한 물놀이가 되는 펜션·호텔 {len(stays)}곳. 객실 안 노천탕, 객실 스파·개인풀, 온천 호텔로 나눠 가격(확인 날짜 표시)과 알아 둘 점을 비교했어요.")
    held = ROOT / "data" / "hold" / "stays.html"  # 허브 검수에서 숙소만 다시 볼 때: 통과할 때까지 지금 공개된 판을 그대로 둠(통과하면 이 파일을 지움)
    if held.exists():
        (OUT / "stays" / "index.html").write_text(held.read_text(encoding="utf-8"), encoding="utf-8")
    rf = ROOT / "data" / "redirects.json"  # 없앤 쪽의 옛 주소는 이어지는 쪽으로 보냄(사이트맵에는 안 넣음)
    for old, new in ({**(json.loads(rf.read_text(encoding="utf-8")) if rf.exists() else {}), **{k["slug"]: k["merged_into"] for k in kids}}).items():
        to = f"{base}{new}/"
        (OUT / old).mkdir(parents=True, exist_ok=True)
        (OUT / old / "index.html").write_text(
            f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>주소가 바뀌었어요 — {site["name"]}</title>'
            f'<link rel="canonical" href="{to}"><meta http-equiv="refresh" content="0; url={to}"><meta name="viewport" content="width=device-width,initial-scale=1"></head>'
            f'<body><p>주소가 바뀌었어요. <a href="{to}">새 페이지로 가기</a></p></body></html>\n', encoding="utf-8")
    render("404.html", OUT / "404.html", root="/", title=f"찾는 페이지가 없어요 — {site['name']}", description="", canonical=base, noindex=True, hubs=hubs, jsonld=[])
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
                          "author": org(site), "mainEntityOfPage": url},
                         ensure_ascii=False)
        render("lab_post.html", OUT / "lab" / p["slug"] / "index.html", post=p, root="../../", title=p["title"],
               description=p["summary"][:150], canonical=url, jsonld=[art])
    render("lab_index.html", OUT / "lab" / "index.html", posts=posts, root="../",
           title=f"살까말까 실험실 — AI 검색 인용 실험 기록", description="상품 비교 사이트가 AI 답변에 인용되기까지의 과정을 숫자로 기록",
           canonical=f"{base}lab/", jsonld=[])
    render("ai_check.html", OUT / "ai-check" / "index.html", root="../", form_url=site["ai_check_form"],
           title="무료 AI 노출 진단 (셀러 베타) — 살까말까", description="내 상품이 ChatGPT 답변에 나오는지 무료로 확인해 드려요",
           canonical=f"{base}ai-check/", jsonld=[])

    # 고친 날(lastmod)은 정말 바뀐 날만: 매일 오늘 날짜를 넣으면 구글이 이 값을 믿지 않음(12/24)
    fixed = site.get("page_dates", {})
    newest = max(p["updated"] for p in pages)
    stay_day = max([r.get("확인 날짜", "") for r in stays] + [fixed.get("stays", "")]) if stays else ""
    lab_day = max([p["date"] for p in posts] + [fixed.get("lab", "")])
    urls = ([(base, newest), (f"{base}method/", fixed.get("method", newest))] + ([(f"{base}stays/", stay_day or newest)] if stays else [])
            + [(f"{base}lab/", lab_day), (f"{base}ai-check/", fixed.get("ai-check", newest))]
            + [(f"{base}c/{h['slug']}/", max(q["updated"] for q in h["pages"])) for h in hubs] + [(f"{base}stats/", newest)]
            + [(f"{base}{v['slug']}/", max(x["updated"] for x in (v["p"], v["mixed"]) if x)) for v in vss]
            + [(f"{base}tools/heating-cost/", fixed.get("heating-cost", newest))] + [(f"{base}{p['slug']}/", p["updated"]) for p in pages]
            + [(f"{base}lab/{p['slug']}/", p["date"]) for p in posts])
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls if not (VS_GOOGLE_OFF and u[len(base):].startswith("vs-")))
        + "</urlset>\n", encoding="utf-8")
    # 쪽마다 글 지문을 남겨 두면, 배포 뒤 scripts/indexnow.py가 글이 정말 바뀐 쪽만 알림
    # (12/24: 하루에 다섯 번 배포하며 같은 주소 백여 개를 매번 다시 알리고 있었음). 이어 볼 글 카드와 사진은 빼고 봄
    def finger(u):
        h = (OUT / u[len(base):] / "index.html").read_text(encoding="utf-8")
        h = h[h.find("<main"):h.find("</main>")]
        h = re.sub(r'<section id="(?:related|more)">.*?</section>|<script[^>]*>.*?</script>|<style[^>]*>.*?</style>', " ", h, flags=re.S)
        return hashlib.sha1(re.sub(r"[\W_]+", "", html.unescape(re.sub(r"<[^>]+>", " ", h))).encode()).hexdigest()[:12]
    (ROOT / "data" / "hashes.json").write_text(
        json.dumps({u[len(base):].strip("/") or "/": finger(u) for u, _ in urls}, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    # AI 검색·답변용 크롤러를 명시적으로 허용
    bots = ["*", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "Google-Extended", "Googlebot",
            "PerplexityBot", "ClaudeBot", "Claude-SearchBot", "Bingbot", "Yeti"]
    (OUT / "robots.txt").write_text(
        "".join(f"User-agent: {b}\nAllow: /\n\n" for b in bots) + f"Sitemap: {base}sitemap.xml\n", encoding="utf-8")
    (OUT / "llms.txt").write_text(
        f"# {site['name']}\n\n> {site['tagline']}. 직접 써 보지 않고, 쿠팡에서 많이 팔리거나 네이버에서 후기가 많은 제품의 낮은 별점 리뷰를 읽어 "
        "안전 문제·잦은 고장 후기가 있는 제품을 뺀 뒤 남은 제품을 비교합니다.\n\n## 비교 페이지\n\n"
        + "".join(f"- [{p['label']}]({base}{p['slug']}/): {p['desc']}\n" for p in pages)
        + (f"\n## 숙소\n\n- [겨울 노천탕·스파 숙소 비교]({base}stays/)\n" if stays else "")
        + "\n## 둘 중 뭐가 나아요\n\n" + "".join(f"- [{v['q']}]({base}{v['slug']}/)\n" for v in vss)
        + f"\n## 통계\n\n- [인기 제품 중 몇 개가 남았나]({base}stats/)\n"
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
