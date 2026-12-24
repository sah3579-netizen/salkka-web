"""비교표 줄 ↔ 원자료(salkka-data 리뷰거름.md)의 같은 제품 줄 대조.
쓰는 법: python3 scripts/check_source.py [salkka-data 폴더]   '다름 0'이면 통과.
12/24에 표를 만들다가 이름이 비슷한 옆 제품 숫자가 들어간 줄이 5개 나와서 만듦.
사람이 원자료를 읽고 맞다고 확인한 줄은 data/원자료_확인.json에 이유와 같이 적어 두면 다시 나오지 않아요(숫자가 바뀌면 다시 나와요).
"""
import csv
import glob
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ARG = [a for a in sys.argv[1:] if not a.startswith("--")]
SRC = pathlib.Path(ARG[0] if ARG else ROOT.parent / "salkka-data")
OKF = ROOT / "data" / "원자료_확인.json"
MORE = {"heater-vs-fan-heater": ["029_", "037_"], "mini-washer": ["P040_", "027_"], "underwear-washer": ["027_"], "carbon-mat": ["_보류_탄소매트"]}


def nums(s):
    return {x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s or "")}


def words(s):
    return [w for w in re.split(r"[\s()·,/\[\]+]+", (s or "").lower()) if len(w) >= 2]


def sign(slug, r):
    return "|".join([slug, r["n"], r.get("p", ""), r.get("bs", ""), r.get("fs", "")])


def main():
    if not (SRC / "projects").exists():
        print("원자료 폴더가 없어 건너뜀:", SRC)
        return
    ok = json.loads(OKF.read_text(encoding="utf-8")) if OKF.exists() else {}
    proj = {}
    for row in csv.reader(open(ROOT / "data" / "source_map.csv", encoding="utf-8-sig")):
        if len(row) >= 2 and row[1].strip():
            proj.setdefault(row[1].strip(), []).append(row[0].strip())
    good = 0
    bad = []
    for f in sorted(glob.glob(str(ROOT / "data" / "pages" / "*.json")) + glob.glob(str(ROOT / "data" / "pending" / "*.json"))):
        p = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        slug = p["slug"]
        if p.get("kind") == "tiers" or not p.get("table"):
            continue
        lines = []
        for k in proj.get(slug, []) + MORE.get(slug, []):
            for g in glob.glob(str(SRC / "projects*" / (k + "*") / "리뷰거름.md")):
                lines += [x for x in pathlib.Path(g).read_text(encoding="utf-8").split("\n") if x.count("|") >= 5 and re.search(r"\d", x)]
        lines = list(dict.fromkeys(lines))
        for r, x in zip(p["table"], p["survivors"] + p["excluded"]):
            mine = set(words(r["n"]) + words(x["name"]) + words(x.get("model")))

            def like(line):
                name = max((c for c in line.strip().strip("|").split("|")[:3] if re.search(r"[가-힣A-Za-z]{2}", c)), key=len, default="")
                w = set(words(re.sub(r"\([^)]*\)|\d{9,}|\*", "", name)))
                return (sum(1 for a in w if any(a in b or b in a for b in mine)) / len(w)) if w else 0
            best = max((like(z) for z in lines), default=0)
            same = [z for z in lines if best >= 0.5 and like(z) >= best - 1e-9]
            have = set().union(*[nums(z) for z in same]) if same else set()
            miss = []
            if nums(r.get("bs")) - have - {"1", "2"}:
                miss.append("후기 수")
            fs = nums((r.get("fs") or "").split(", ")[0])
            if len(re.findall(r"\d+", r.get("fs") or "")) >= 2 and fs - have - {"0"}:
                miss.append("고장 수")
            if not miss:
                good += 1
            elif sign(slug, r) in ok:
                good += 1
            else:
                bad.append((slug, r, miss, same[:2]))
    if "--적기" in sys.argv:  # 사람이 읽고 확인한 뒤에만
        for slug, r, miss, _ in bad:
            ok.setdefault(sign(slug, r), "원자료를 읽고 확인함(" + "·".join(miss) + ")")
        OKF.write_text(json.dumps(ok, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("확인 목록", len(ok))
        return
    for slug, r, miss, same in bad:
        print(f"- {slug} | {r['n']} | 표: {r.get('p')} · {r.get('bs')} · {r.get('fs')} ← {'·'.join(miss)}가 원자료 줄과 다름")
        for z in same:
            print("     원자료:", re.sub(r"\*", "", z)[:230])
    print(f"맞음 {good} · 다름 {len(bad)}")


main()
