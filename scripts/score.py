"""비교 페이지 채점기 (100점, 20항목 × 5점). 채점표: 비공개 저장소 salkka-data/사이트_채점/채점표.md

쓰는 법: python3 build.py 뒤에
  python3 scripts/score.py                 # _site 의 모든 비교 페이지
  python3 scripts/score.py slug1 slug2     # 고른 페이지만
  python3 scripts/score.py --site 폴더 --json 결과.json
휴대폰 폭 375px 화면을 실제로 띄워 재요(playwright + chrome 필요). 100점이 아니면 빠진 항목을 적어 줘요.
"""
import argparse
import functools
import http.server
import json
import pathlib
import re
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent

NAMES = {
    1: "제목", 2: "설명글·공유 그림", 3: "첫 화면 날짜·고른 방법", 4: "위쪽 요약", 5: "첫 사진 위치",
    6: "제품마다 사진", 7: "한눈에 비교표", 8: "누구에게 맞는지", 9: "좋은 점·아쉬운 점", 10: "종류 차이",
    11: "사기 전 확인", 12: "가격·확인 날짜", 13: "드는 돈·관리", 14: "직접 센 숫자", 15: "뺀 제품·이유",
    16: "실제 후기·출처", 17: "광고 표시·기준", 18: "구매 버튼", 19: "질문 4·이어 볼 글 3", 20: "읽기 편함",
}

JS = r"""
() => {
  const Y = e => e.getBoundingClientRect().top + scrollY;
  const T = e => (e && e.innerText || '').replace(/\s+/g, ' ').trim();
  const A = (s, r) => [...(r || document).querySelectorAll(s)];
  const until = y => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let o = '';
    while (w.nextNode()) { const p = w.currentNode.parentElement; if (!p || /SCRIPT|STYLE/.test(p.tagName)) continue;
      const r = document.createRange(); r.selectNodeContents(w.currentNode); const b = r.getBoundingClientRect();
      if (b.height && b.top + scrollY < y) o += w.currentNode.textContent + ' '; } return o.replace(/\s+/g, ' '); };
  const posts = A('.post').map(e => ({ text: T(e), img: !!e.querySelector('img[src]'), buy: A('a.buy', e).length,
    who: !!e.querySelector('.who'), good: /👍|좋은 점|좋다는 말/.test(T(e)), bad: /👎|아쉬운 점|아쉽다는 말|주의:/.test(T(e)) }));
  const img = A('main img[src]').map(e => ({ y: Y(e), src: e.getAttribute('src') }));
  const buys = A('main a.buy').map(e => ({ y: Y(e), h: e.getBoundingClientRect().height }));
  const tables = A('main table').map(t => ({ rows: A('tbody tr', t).length, cols: A('thead th', t).length, id: (t.closest('section') || {}).id || '' }));
  const items = s => A(s).map(T);
  const ps = A('main p, main li, main td').filter(e => T(e).length > 25).map(e => parseFloat(getComputedStyle(e).fontSize)).sort((a, b) => a - b);
  const ad = document.querySelector('main .ad');
  return { title: document.title, desc: (document.querySelector('meta[name=description]') || {}).content || '',
    og: (document.querySelector('meta[property="og:image"]') || {}).content || '', first: until(812), upper: until(1200),
    picks: A('.picks li').map(e => ({ y: Y(e), t: T(e), buy: !!e.querySelector('a.buy') })), summary: T(document.querySelector('.answer')),
    posts, img, buys, tables, tip: T(document.querySelector('.tip')) + ' ' + A('.tip').map(T).join(' '),
    tiers: items('.tierh'), types: A('#types [data-type], #types li, #types tbody tr').map(T), check: A('#check li, #compare h3 + ul li').map(T),
    checkh: /사기 전/.test(T(document.querySelector('main'))), upkeep: items('#upkeep li'), as: A('.post').filter(e => /AS 이야기/.test(T(e))).length,
    excluded: items('#excluded li'), criteria: items('#criteria li'), quotes: items('#quotes li').length, sources: A('#sources a, #excluded .small a').length,
    notfor: items('#notfor li').length, faq: A('#faq h3').length, related: A('#related a').filter(a => !/\/c\//.test(a.getAttribute('href'))).length,
    adY: ad ? Y(ad) : null, body: ps.length ? ps[Math.floor(ps.length / 2)] : 0, over: document.documentElement.scrollWidth - innerWidth,
    alldates: A('.post').map(e => (T(e).match(/\d{4}년 \d{1,2}월 \d{1,2}일(?= 쿠팡\)| 네이버\)|\s*기준| 확인)/g) || [])).flat(),
    note: A('#compare > p.small').map(T).join(' '), main: T(document.querySelector('main')).length,
    links: A('main a[href], footer a[href]').map(a => a.href), height: document.documentElement.scrollHeight };
}
"""


def norm(s):
    return re.sub(r"\s+", "", s or "")


def head(name):
    """제품 이름의 앞 낱말(견줄 때 씀)"""
    w = re.sub(r"[()\[\]]", " ", name).split()
    return norm(w[0]) if w else ""


def selected(p, by):
    """고른 제품: 남은 제품, 대형가전은 모델, 모두 뺀 페이지는 대신 볼 제품"""
    if p.get("kind") == "tiers":
        return [m for t in p["tiers"] for m in t["models"]], "tiers"
    if p.get("survivors"):
        join = [by[a["page"]]["survivors"][a["i"]] for a in p.get("also", []) if a.get("sel") and a["page"] in by]  # 결론에 같이 놓은 다른 비교의 제품(12/29)
        return [x for x in p["survivors"] if x.get("pick") is not False] + join, "single" if p.get("single") else "normal"  # 카드로 보여 주는 제품만(12/25)
    alts = []
    for a in p.get("alts", []):
        q = by.get(a["page"])
        qs = q and (q.get("survivors") or [m for t in q.get("tiers", []) for m in t["models"]])
        if qs and len(qs) > a["i"]:
            alts.append(qs[a["i"]])
    return alts, "none"


def score(p, d, by, site, base):
    sel, kind = selected(p, by)
    n, s, why = max(len(sel), 1), {}, {}
    excl = p.get("excluded", [])

    def put(k, pts, msg=""):
        s[k] = pts
        if pts < 5:
            why[k] = msg

    # A. 검색에서 눌리게
    name = p.get("display_name") or re.sub(r"\s*(추천|비교)$", "", p["keyword"]).strip()
    t = re.split(r"\s*\|\s*살까말까", d["title"])[0]
    keys = [norm(name)] + [norm(k) for k in [p["keyword"], *p.get("related_keywords", [])]]
    near = any(k and norm(t).find(k) in range(0, 13) for k in keys) or any(head(w) and head(w) in norm(t)[:15] for w in [name])
    miss = [m for ok, m in ((near, "찾는 말이 앞에 없음"), (re.search(r"\d", t), "숫자 없음"), (len(t) <= 45, f"{len(t)}자로 김")) if not ok]
    put(1, 5 if not miss else 3 if len(miss) == 1 else 0, ", ".join(miss))
    names = [head(x["name"]) for x in sel]
    ans = any(x and x in norm(d["desc"]) for x in names) or (kind == "none" and re.search(r"모두 뺐|모두 탈락|남은 제품이 없", d["desc"]))
    put(2, (3 if ans and len(d["desc"]) >= 60 else 0) + (2 if d["og"] else 0), ", ".join(m for ok, m in ((ans, "설명글에 답 없음"), (d["og"], "공유 그림 없음")) if not ok))
    dt = re.search(r"\d{1,2}월 \d{1,2}일", d["first"])
    how = re.search(r"(후기|리뷰|평점)[^.]{0,40}(읽|세|거르|걸러|모아|걸렀)", d["first"]) and re.search(r"\d+\s*(개|건)", d["first"])
    put(3, 5 if dt and how else 3 if dt or how else 0, "날짜" if not dt else "고른 방법")

    # B. 첫 화면에서 붙잡기
    up = [k for k in d["picks"] if k["y"] < 1200 and re.search(r"\d[\d,]*\s*(?:만|천)?\s*(?:\d천)?\s*원", k["t"])]
    need = min(n, 3)
    if len(up) >= need and sel:
        put(4, 5)
    elif up:
        put(4, 3, f"{len(up)}/{need}줄")
    else:
        put(4, 2 if sel and all(x in norm(d["summary"]) for x in names) else 0, "'이런 분 → 이 제품' 줄 없음")
    y0 = min((i["y"] for i in d["img"]), default=99999)
    put(5, 5 if y0 <= 1000 else 3 if y0 <= 1600 else 0, "사진 없음" if y0 == 99999 else f"첫 사진 {int(y0)}px")
    k = sum(1 for x in d["posts"] if x["img"])
    put(6, 5 if sel and k >= n else 3 if k * 2 > n else 0, f"사진 {k}/{n}")
    total = {"tiers": n, "single": 3}.get(kind, len(p.get("survivors", [])) + len(excl))
    cols = 2 if kind == "single" else 4
    best = [t for t in d["tables"] if t["id"] in ("table", "compare", "reasons") and t["cols"] >= cols]
    rows = max((t["rows"] for t in best), default=0)
    put(7, 5 if rows >= total else 3 if rows >= n and rows else 0, f"표 {rows}/{total}줄")

    # C. 고르게 돕기
    tip = norm(d["tip"])
    who = sum(1 for x in d["posts"] if x["who"])
    if who >= n and sel:
        put(8, 5)
    elif (kind == "tiers" and sum("—" in h for h in d["tiers"]) >= n) or (sel and kind == "normal" and all(x in tip for x in names)):
        put(8, 5)
    else:
        put(8, 3 if who or any(x in tip for x in names) else 0, f"{who}/{n}개만")
    g, b = sum(x["good"] for x in d["posts"]), sum(x["bad"] for x in d["posts"])
    put(9, 5 if sel and g >= n and b >= n else 2 if (g >= n or b >= n) and sel else 0, "좋은 점 없음" if g < n else "아쉬운 점 없음")
    put(10, 5 if len(d["types"]) >= 2 else 0, "종류 차이 없음")
    put(11, 5 if len(d["check"]) >= 3 else 0, f"{len(d['check'])}개")
    priced = sum(1 for x in d["posts"] if re.search(r"\d[\d,]*\s*(?:만|천)?\s*(?:\d천)?\s*원", x["text"]))
    clash = [x for x in re.findall(r"\d{4}년 \d{1,2}월 \d{1,2}일", d["note"]) if d["alldates"] and x not in d["alldates"]]
    dated = d["alldates"] or re.search(r"\d{1,2}월 \d{1,2}일 기준", d["note"]) or all(re.search(r"\d{1,2}월 \d{1,2}일", x["text"]) for x in d["posts"])
    put(12, 5 if sel and priced >= n and dated and not clash else 3 if priced >= n and sel else 0, "가격 날짜가 서로 다름" if clash else "가격이나 날짜 없음")
    put(13, 5 if len(d["upkeep"]) >= 2 or d["as"] >= 2 else 0, "드는 돈·관리 없음")

    # D. 믿게 하기
    c = sum(1 for x in d["posts"] if re.search(r"\d[\d,]*\s*(개|건) 중 [^.]{0,30}?\d", x["text"]))
    put(14, 5 if sel and c >= n else 3 if c else 0, f"{c}/{n}개만")
    if kind == "tiers":
        ok = any(re.search(r"뺌|뺐|제외", x) for x in d["criteria"])
    elif kind == "single":
        ok = d["notfor"] >= 2
    else:
        ok = len(d["excluded"]) >= len(excl)
    put(15, 5 if ok else 0, "뺀 이유 없음" if kind != "single" else "'사지 마세요' 없음")
    put(16, 5 if d["quotes"] >= 2 or d["sources"] >= 2 else 0, f"후기 말 {d['quotes']}·출처 {d['sources']}")
    yb = min((x["y"] for x in d["buys"]), default=99999)
    adok = (d["adY"] is not None and d["adY"] < yb) if d["buys"] else True
    put(17, (3 if adok else 0) + (2 if len(d["criteria"]) >= 3 else 0), "광고 표시 위치" if not adok else "기준 없음")

    # E. 다음 행동·읽기 편함
    each = sum(1 for x in d["posts"] if x["buy"])
    top = any(x["y"] < 1200 for x in d["buys"])
    put(18, 5 if sel and each >= n and top else 3 if each >= n and sel else 0, "위쪽 버튼 없음" if each >= n else f"버튼 {each}/{n}")
    put(19, (3 if d["faq"] >= 4 else 0) + (2 if d["related"] >= 3 else 0), f"질문 {d['faq']}·이어 볼 글 {d['related']}")
    bad = []
    if d["body"] < 16:
        bad.append(f"글씨 {d['body']}px")
    if d["over"] > 0:
        bad.append(f"옆으로 {d['over']}px 넘침")
    if any(x["h"] < 44 for x in d["buys"]):
        bad.append(f"버튼 {min(x['h'] for x in d['buys']):.0f}px")
    for i in d["img"]:
        f = site / i["src"].lstrip("/").split("?")[0]
        if i["src"].startswith("/") and not f.exists():
            bad.append("사진 파일 없음")
        elif i["src"].startswith("/") and f.stat().st_size > 200 * 1024:
            bad.append(f"사진 {f.stat().st_size // 1024}KB")
        elif i["src"].startswith("http"):
            bad.append("바깥 원본 사진(크기 못 줄임)")
    for u in d["links"]:
        if u.startswith(base):
            f = site / u[len(base):].split("#")[0].split("?")[0]
            if not (f.is_file() or (f / "index.html").exists()):
                bad.append("깨진 링크 " + u[len(base):])
    html = (site / p["slug"] / "index.html").read_text(encoding="utf-8")
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            json.loads(m.group(1))
        except ValueError:
            bad.append("구조화 데이터 오류")
    put(20, 2 if bad else 5, ", ".join(dict.fromkeys(bad)))
    return s, why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--data", nargs="*", default=[str(ROOT / "data" / "pages")])
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    site = pathlib.Path(a.site)
    pages = [json.loads(f.read_text(encoding="utf-8")) for d in a.data for f in sorted(pathlib.Path(d).glob("*.json"))]
    by = {p["slug"]: p for p in pages}
    todo = [p for p in pages if not p.get("merged_into") and (not a.slugs or p["slug"] in a.slugs) and (site / p["slug"] / "index.html").exists()]

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *x):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/"
    out = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome" if pathlib.Path("/usr/bin/google-chrome").exists() else None)
        pg = b.new_page(viewport={"width": 375, "height": 812}, device_scale_factor=1, is_mobile=True, has_touch=True)
        pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
        for p in todo:
            pg.goto(base + p["slug"] + "/", wait_until="load")
            d = pg.evaluate(JS)
            s, why = score(p, d, by, site, base)
            out[p["slug"]] = {"score": sum(s.values()), "items": s, "why": {NAMES[k]: v for k, v in why.items()}, "chars": d["main"], "height": d["height"]}
        b.close()
    srv.shutdown()
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    v = sorted(x["score"] for x in out.values())
    if not a.quiet:
        for k, x in sorted(out.items(), key=lambda kv: kv[1]["score"]):
            print(f"{x['score']:3d} {k}" + ("" if x["score"] == 100 else "  ← " + " · ".join(f"{m}: {w}" if w else m for m, w in x["why"].items())))
    if v:
        print(f"{len(v)}페이지 평균 {sum(v) / len(v):.1f}점 · 가장 낮은 {v[0]} · 100점 {sum(1 for x in v if x == 100)}페이지")


if __name__ == "__main__":
    main()
