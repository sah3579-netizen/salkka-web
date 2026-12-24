"""배포 뒤 바뀐 페이지를 IndexNow로 알림 (Bing·네이버 등). 구글은 IndexNow를 받지 않아서 사이트맵으로 감.
실행: python scripts/indexnow.py [바뀐 slug ...]  (slug 없으면 홈만)
키 파일: static/root/<키>.txt → https://sah3579-netizen.github.io/salkka-web/<키>.txt
"""
import datetime as dt, json, pathlib, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
base = site["base_url"].rstrip("/") + "/"
key = (ROOT / ".indexnow-key").read_text().strip()
# 12/24: 커밋 여러 개를 한꺼번에 올리면 마지막 커밋의 페이지만 알리던 것 → 오늘(한국 날짜) 고친 페이지를 모두 알림
today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date().isoformat()
load = lambda p: json.loads((ROOT / "data" / p).read_text(encoding="utf-8"))
new = [d["slug"] for d in (load(f"pages/{f.name}") for f in sorted((ROOT / "data" / "pages").glob("*.json"))) if d.get("updated") == today]
slugs = list(dict.fromkeys([s for s in sys.argv[1:] if s] + new))
if len(new) >= 20:  # 틀을 바꾼 날: 모음·A vs B·숙소·통계까지
    slugs += [x for x in [f"c/{h['slug']}" for h in load("hubs.json")] + [v["slug"] for v in load("vs.json")] + ["stays", "stats", "method", "tools/heating-cost"] if x not in slugs]
urls = [base] + [f"{base}{s}/" for s in slugs]
if any(s.startswith("lab/") for s in slugs):
    urls += [f"{base}lab/", f"{base}ai-check/"]
from urllib.parse import urlparse
u = urlparse(base)
# 자체 도메인(경로가 /)이면 그 도메인 맨 위, github.io/salkka-web 이면 사용자 사이트 맨 위의 키 파일을 씀
key_root = f"{u.scheme}://{u.netloc}/" if u.path in ("", "/") else "https://sah3579-netizen.github.io/"
body = {"host": u.netloc, "key": key, "keyLocation": f"{key_root}{key}.txt", "urlList": urls}
for ep in ["https://api.indexnow.org/indexnow", "https://searchadvisor.naver.com/indexnow"]:
    req = urllib.request.Request(ep, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(ep, r.status, len(urls), "개")
    except Exception as e:  # 알림 실패는 배포를 막지 않음
        print(ep, "실패:", repr(e)[:200])
