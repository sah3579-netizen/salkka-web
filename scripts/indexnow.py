"""배포 뒤 바뀐 페이지를 IndexNow로 알림 (Bing·네이버 등). 구글은 IndexNow를 받지 않아서 사이트맵으로 감.
실행: python scripts/indexnow.py [바뀐 slug ...]  (slug 없으면 홈만)
키 파일: static/root/<키>.txt → https://sah3579-netizen.github.io/salkka-web/<키>.txt
"""
import json, pathlib, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
base = site["base_url"].rstrip("/") + "/"
key = (ROOT / ".indexnow-key").read_text().strip()
urls = [base] + [f"{base}{s}/" for s in sys.argv[1:] if s]
if any(s.startswith("lab/") for s in sys.argv[1:]):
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
