"""값 이야기가 지금 값과 맞는지 보는 검사(_site 기준). 쿠팡 값은 매일 바뀌어서, 글 속 'N만 원대'가 옛 값이 되기 쉬워요.
쓰는 법: python3 build.py && python3 scripts/check_prices.py [--site DIR]   아무것도 안 나오면 통과.
- 이런 분께·좋은 점에 적힌 값이 지금 값과 다르면 알려 줌
- '가장 싸요·더 싸요'가 지금 값 순서와 다르면 알려 줌
- 글 속 'N만 원대'가 본 제품 가운데 어느 값과도 안 맞으면 알려 줌
"""
import glob
import json
import pathlib
import re
import sys

from bs4 import BeautifulSoup

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = pathlib.Path(sys.argv[sys.argv.index("--site") + 1]) if "--site" in sys.argv else ROOT / "_site"
TIER = r"(\d+)(만|천)(?:\s*(\d)천)?\s*원(대|이에요|예요)?"


def won(t):
    t = (t or "").replace(",", "")
    m = re.search(r"(\d{4,})\s*원", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)만\s*(?:(\d)천)?", t)
    if m:
        return int(m.group(1)) * 10000 + int(m.group(2) or 0) * 1000
    m = re.search(r"(\d)천", t)
    return int(m.group(1)) * 1000 if m else None


def fits(m, price):
    """'6만 원대'가 이 값과 맞는지. 20·30만 원대는 넓게 봄"""
    n, u, k, _ = m.groups()
    unit = 10000 if u == "만" else 1000
    v = int(n) * unit + int(k or 0) * 1000
    step = 1000 if k else unit
    if int(n) % 10 == 0 and int(n) >= 10 and u == "만" and not k:
        step = 10 * unit if int(n) < 100 else 10 * unit
    return v <= price < v + step


def main():
    bad = 0
    for f in sorted(glob.glob(str(ROOT / "data/pages/*.json"))):
        p = json.load(open(f, encoding="utf-8"))
        h = SITE / p["slug"] / "index.html"
        if not h.exists():
            continue
        d = BeautifulSoup(h.read_text(encoding="utf-8"), "html.parser")
        posts = d.select("#compare .post")
        now = [(x.select_one("h3").get_text(" ", strip=True), won(x.select_one(".pprice b").get_text())) for x in posts]
        for x, (n, pr) in zip(posts, now):
            for el in x.select(".who, .pros li"):
                t = el.get_text(" ", strip=True)
                if re.search(r"기준\)|\(\d+월 \d+일|\(12월|\(11월|비싼 대신|값 차이", t):
                    continue
                for m in re.finditer(TIER, t):
                    if pr and not fits(m, pr) and "수리" not in t:
                        bad += 1
                        print(f"{p['slug']} | {n} | 지금 {pr:,}원 | {t}")
                ps = [q for _, q in now if q]
                if pr and len(ps) > 1 and re.search(r"가장 싸|제일 싸", t) and pr > min(ps):
                    bad += 1
                    print(f"{p['slug']} | {n} | 지금은 가장 싸지 않음({pr:,}원) | {t}")
                elif pr and len(ps) > 1 and re.search(r"더 싸|싸게", t) and pr == max(ps):
                    bad += 1
                    print(f"{p['slug']} | {n} | 지금은 더 비쌈({pr:,}원) | {t}")
        prices = [q for _, q in now if q] + [won(r.get("p")) or 0 for r in p.get("table", [])]
        prices += [won(m["price"]) for t in p.get("tiers", []) for m in t["models"]]
        for g in glob.glob(str(ROOT / "data/pages/*.json")):  # 이 쪽에 합친 쪽들의 값
            k = json.load(open(g, encoding="utf-8"))
            if k.get("merged_into") == p["slug"]:
                prices += [won(r.get("p")) or 0 for r in k.get("table", [])] + [won(s.get("price")) or 0 for s in k["survivors"]]
        for sel in ("#answer > p", "#answer .drop ~ p", ".tip", "#faq", "h1", "meta[name=description]"):
            for el in d.select(sel):
                t = el.get("content") or el.get_text(" ", strip=True)
                for m in re.finditer(r"(\d+)(만|천)(?:\s*(\d)천)?\s*원(대)", t):
                    pre = t[max(0, m.start() - 3):m.start()]
                    if re.search(r"[~\-–]\s*$", pre) or re.match(r"\s*[~–]", t[m.end():]):
                        continue
                    if re.search(r"예산|다른 비교|비교도 같이|초음파 케리프|무선 (?:상품|미니세탁)", t[max(0, m.start() - 40):m.end() + 20]):  # 다른 페이지 제품이나 없는 제품 이야기
                        continue
                    if prices and not any(fits(m, q) for q in prices if q):
                        bad += 1
                        print(f"{p['slug']} | 글 속 '{m.group(0)}'에 맞는 제품 값이 없음 | …{t[max(0, m.start() - 26):m.end() + 8]}…")
    print("값 어긋남", bad, "건")


if __name__ == "__main__":
    main()
