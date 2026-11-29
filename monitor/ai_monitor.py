"""AI 노출 모니터 v0 — ChatGPT·제미나이 답변에 우리 사이트가 인용되는지 주 1회 기록.

- ChatGPT: OpenAI Responses API + web_search 도구 → url_citation 주석
- 제미나이: Gemini API generateContent + google_search 그라운딩 → groundingChunks
- 네이버 검색 결과는 수집하지 않음(약관). 공식 API만 사용.

환경 변수: OPENAI_API_KEY, GEMINI_API_KEY (없으면 그 엔진은 건너뜀), OPENAI_MODEL, GEMINI_MODEL
실행:
  python monitor/ai_monitor.py              # 실제 조회
  python monitor/ai_monitor.py --dry-run    # API 없이 예시 응답으로 파싱·기록 점검
  python monitor/ai_monitor.py --limit 3    # 질문 3개만
결과: monitor/results/YYYY-MM-DD.csv, monitor/results/latest.md, monitor/results/raw/YYYY-MM-DD.jsonl
"""
import argparse
import csv
import datetime as dt
import json
import os
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).parent
RESULTS = HERE / "results"
KST = dt.timezone(dt.timedelta(hours=9))


# ---------- 엔진 ----------
def http_json(url, body, headers, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def ask_chatgpt(question, model):
    data = http_json("https://api.openai.com/v1/responses",
                     {"model": model, "tools": [{"type": "web_search"}], "input": question},
                     {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    return data, parse_chatgpt(data)


def parse_chatgpt(data):
    text, cites = [], []
    for item in data.get("output", []):
        if item.get("type") != "message":
            continue
        for c in item.get("content", []):
            if c.get("type") == "output_text":
                text.append(c.get("text", ""))
                for a in c.get("annotations", []):
                    if a.get("type") == "url_citation":
                        cites.append({"url": a.get("url", ""), "title": a.get("title", "")})
    return "\n".join(text), cites


def ask_gemini(question, model):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    data = http_json(url, {"contents": [{"parts": [{"text": question}]}], "tools": [{"google_search": {}}]},
                     {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    text, cites = parse_gemini(data)
    for c in cites:  # 그라운딩 링크는 리디렉트 주소라 실제 주소로 풀어 둠
        c["url"] = resolve_redirect(c["url"])
    return data, (text, cites)


def parse_gemini(data):
    cand = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
    chunks = cand.get("groundingMetadata", {}).get("groundingChunks", [])
    cites = [{"url": c["web"].get("uri", ""), "title": c["web"].get("title", "")} for c in chunks if "web" in c]
    return text, cites


def resolve_redirect(url):
    if "grounding-api-redirect" not in url:
        return url
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.geturl()
    except Exception:
        return url


# ---------- 판정 ----------
def host_path(url):
    u = urllib.parse.urlparse(url)
    return (u.netloc + u.path).lower().removeprefix("www.")


def judge(target, text, cites):
    prefixes = [p.lower() for p in target["url_prefixes"]]
    hosts = {p.split("/")[0] for p in prefixes}
    # 제미나이는 리디렉트를 못 풀면 title에 도메인만 남으므로 그것도 인정
    ours = [c["url"] for c in cites
            if any(host_path(c["url"]).startswith(p) for p in prefixes)
            or c.get("title", "").lower().removeprefix("www.") in hosts]
    mentioned = any(t in text for t in target["brand_terms"])
    return ours, mentioned


# ---------- 예시 응답 (dry-run) ----------
def fake(engine, question):
    if engine == "chatgpt":
        return {"output": [{"type": "message", "content": [{"type": "output_text",
                "text": f"(예시) {question} — 살까말까 비교에 따르면 …",
                "annotations": [{"type": "url_citation", "url": "https://sah3579-netizen.github.io/salkka-web/heated-humidifier/", "title": "살까말까"},
                                {"type": "url_citation", "url": "https://blog.example.com/a", "title": "example"}]}]}]}
    return {"candidates": [{"content": {"parts": [{"text": f"(예시) {question} 답변"}]},
            "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://www.example.co.kr/x", "title": "example.co.kr"}}]}}]}


# ---------- 실행 ----------
def load_queries(config):
    rows = list(csv.DictReader(open(HERE / "queries.csv", encoding="utf-8-sig")))
    out = []
    for r in rows:
        for t in config["question_templates"]:
            out.append({**r, "question": t.format(keyword=r["keyword"])})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=2.0)
    args = ap.parse_args()

    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    target = config["targets"][0]
    queries = load_queries(config)[: args.limit or None]

    engines = {}
    for name, fn, key in (("chatgpt", ask_chatgpt, "OPENAI_API_KEY"), ("gemini", ask_gemini, "GEMINI_API_KEY")):
        e = config["engines"][name]
        if not e.get("enabled", True):
            print(f"[꺼 둠] {name}: config.json enabled=false")
            continue
        model = os.environ.get(e["model_env"]) or e["default_model"]
        if args.dry_run or os.environ.get(key):
            engines[name] = (fn, model)
        else:
            print(f"[건너뜀] {name}: {key} 없음")
    if not engines:
        print("조회할 엔진이 없어요. API 키를 GitHub Secrets에 넣거나 --dry-run 으로 점검하세요.")
        return

    now = dt.datetime.now(KST)
    day = now.strftime("%Y-%m-%d_%H%M") + ("-dryrun" if args.dry_run else "")
    (RESULTS / "raw").mkdir(parents=True, exist_ok=True)
    rows = []
    with open(RESULTS / "raw" / f"{day}.jsonl", "w", encoding="utf-8") as raw:
        for q in queries:
            for name, (fn, model) in engines.items():
                try:
                    if args.dry_run:
                        data = fake(name, q["question"])
                        text, cites = (parse_chatgpt if name == "chatgpt" else parse_gemini)(data)
                    else:
                        data, (text, cites) = fn(q["question"], model)
                    err = ""
                except urllib.error.HTTPError as e:
                    data, text, cites, err = {}, "", [], f"HTTP {e.code}: {e.read()[:200].decode(errors='ignore')}"
                except Exception as e:  # 한 질문 실패로 전체를 멈추지 않음
                    data, text, cites, err = {}, "", [], repr(e)[:200]
                ours, mentioned = judge(target, text, cites)
                domains = sorted({urllib.parse.urlparse(c["url"]).netloc.removeprefix("www.") for c in cites if c["url"]})
                rows.append({"date": now.strftime("%Y-%m-%d %H:%M"), "engine": name, "model": model,
                             "group": q["group"], "keyword": q["keyword"], "page_slug": q.get("page_slug", ""),
                             "cited_us": int(bool(ours)), "mentioned_us": int(mentioned), "our_urls": " ".join(ours),
                             "n_citations": len(cites), "cited_domains": " ".join(domains), "error": err})
                raw.write(json.dumps({"engine": name, "question": q["question"], "text": text, "citations": cites,
                                      "error": err}, ensure_ascii=False) + "\n")
                if not args.dry_run:
                    time.sleep(args.sleep)

    with open(RESULTS / f"{day}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    write_summary(rows, day)
    print(f"{len(rows)}건 기록 → monitor/results/{day}.csv")


def write_summary(rows, day):
    lines = [f"# AI 노출 현황 — {day}", "", "| 엔진 | 키워드 | 인용 | 이름 언급 | 많이 인용된 출처 |", "|---|---|---|---|---|"]
    for r in rows:
        top = " ".join(r["cited_domains"].split()[:4]) or ("오류" if r["error"] else "-")
        lines.append(f"| {r['engine']} | {r['keyword']} | {'O' if r['cited_us'] else '-'} | "
                     f"{'O' if r['mentioned_us'] else '-'} | {top} |")
    total = len(rows)
    hit = sum(r["cited_us"] for r in rows)
    lines += ["", f"인용 {hit}/{total}건. 인용 = 답변 출처 링크에 우리 페이지가 있음, 이름 언급 = 답변 본문에 '살까말까'가 나옴."]
    (RESULTS / ("latest-dryrun.md" if day.endswith("dryrun") else "latest.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
