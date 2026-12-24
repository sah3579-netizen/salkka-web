"""배포 뒤 바뀐 페이지를 IndexNow로 알림 (Bing·네이버 등). 구글은 IndexNow를 받지 않아서 사이트맵으로 감.
실행: python scripts/indexnow.py [바뀐 slug ...]  (여기에 data/hashes.json에서 글이 바뀐 쪽을 더함. 하나도 없으면 알리지 않음)
키 파일: static/root/<키>.txt → https://sah3579-netizen.github.io/salkka-web/<키>.txt
"""
import json, os, pathlib, subprocess, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
base = site["base_url"].rstrip("/") + "/"
key = (ROOT / ".indexnow-key").read_text().strip()
load = lambda p: json.loads((ROOT / "data" / p).read_text(encoding="utf-8"))


def changed():
    """지난번 올린 뒤 글이 바뀐 쪽만(data/hashes.json 견줌). 같은 주소를 배포마다 다시 알리면 검색엔진이 알림을 믿지 않게 됨(12/24)."""
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        return []  # 손으로 돌릴 때는 워크플로가 모든 쪽을 넘겨 줌
    before = "HEAD~1"
    try:
        sha = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text()).get("before", "")
        if len(sha) == 40 and set(sha) != {"0"}:  # 여러 커밋을 한꺼번에 올렸을 때도 올리기 전 상태와 견줌
            if subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", sha], cwd=ROOT).returncode == 0:
                before = sha
    except (KeyError, OSError, ValueError):
        pass
    r = subprocess.run(["git", "show", f"{before}:data/hashes.json"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print("견줄 지난 지문이 없음 — 넘겨받은 쪽만 알림")
        return []
    old, now = json.loads(r.stdout), load("hashes.json")
    return [k for k, v in now.items() if old.get(k) != v]


slugs = list(dict.fromkeys([s for s in sys.argv[1:] if s] + changed()))
if not slugs:
    print("글이 바뀐 쪽 없음 — 알리지 않음")
    sys.exit()
urls = list(dict.fromkeys([base] + [base if s == "/" else f"{base}{s}/" for s in slugs]))
if any(s.startswith("lab/") for s in slugs):
    urls += [u for u in (f"{base}lab/", f"{base}ai-check/") if u not in urls]
print("알리는 쪽:", " ".join(slugs)[:3000])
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
