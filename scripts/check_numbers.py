"""한 페이지 안에서 숫자가 서로 어긋나는지 보는 검사 (비교표 ↔ 뺀 이유 ↔ 남은 제품 글).
쓰는 법: python3 scripts/check_numbers.py [slug …]   어긋난 줄만 나와요. 아무것도 안 나오면 통과.
"""
import glob
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def num(s):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s or "")
    return float(m.group(0).replace(",", "")) if m else None



def frac(s):
    m = re.search(r"(\d[\d,]*)개 중 (?:약 )?(?:1~2점 )?(\d[\d,]*)개", s or "")
    return (int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))) if m else None


WORDS = {"하나": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4, "다섯": 5}


def texts(o, path=""):
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, list):
        for i, x in enumerate(o):
            yield from texts(x, f"{path}[{i}]")
    elif isinstance(o, dict):
        for k, x in o.items():
            if k not in ("image", "link", "link_code", "photo", "naver_link", "url"):
                yield from texts(x, f"{path}.{k}" if path else k)


def check(p):
    out = []
    T = p.get("table", [])
    names = [(s["name"], s.get("bad_ratio", ""), s.get("note", ""), True) for s in p.get("survivors", [])] + \
            [(e["name"], e.get("bad_ratio", ""), e.get("reason", ""), False) for e in p.get("excluded", [])]
    if p.get("kind") != "tiers" and T and len(T) != len(names):
        out.append(f"표 {len(T)}줄 ≠ 제품 {len(names)}개")
    if p.get("kind") != "tiers" and p.get("sample_size") and T and len(T) != p["sample_size"]:
        out.append(f"표 {len(T)}줄 ≠ 본 제품 {p['sample_size']}개 (여러 제품을 한 줄에 묶지 않기)")
    if p.get("kind") != "tiers" and not p.get("single"):  # 판정이 바뀐 뒤 옛 개수가 남은 글
        for path, x in texts(p):
            for m in re.finditer(r"남은\s*(?:(\d+)(?:개|대|종)|(하나|둘|셋|넷|다섯|두|세|네)(?= |$|[이은는을예]| 제품))", x):
                v = int(m.group(1)) if m.group(1) else WORDS[m.group(2)]
                if v != len(p["survivors"]) and "다른 비교" not in x[max(0, m.start() - 14):m.start()]:
                    out.append(f"남은 제품은 {len(p['survivors'])}개인데 글은 ‹{x[max(0, m.start() - 12):m.end() + 12]}› {path}")
    for r, (n, b, txt, keep) in zip(T, names):
        if r.get("c"):
            continue
        if keep != (r.get("i") is not None):
            out.append(f"{n}: 표의 남음/뺌이 다름")
        a, c = num(r.get("b")), num(re.match(r"[^(]*", b or "").group(0))
        if a is not None and c is not None and "개" not in b.split("(")[0] and abs(a - c) > 0.06:
            out.append(f"{n}: 나쁜 후기 비율 표 {a} ≠ 글 {c}")
        for k, v in (("b", "bs"), ("f", "fs")):
            z, q = frac(r.get(v)), num(r.get(k))
            if z and q is not None and z[0] and abs(z[1] * 100 / z[0] - q) > (1.0 if q >= 10 else 0.12 if "." in r.get(k, "") else 0.55) and "넘" not in r.get(k, "") + r.get(v, ""):
                out.append(f"{n}: 표 계산 {z[1]}/{z[0]} ≠ {q}%")
        f = num(r.get("f"))
        for m in re.finditer(r"(\d+)(?:개|건)? 중 (?:약 )?(\d+)(?:건|개)[^.()]{0,12}\((?:약 )?(\d+(?:\.\d+)?)%", txt):
            q = float(m.group(3))
            if int(m.group(1)) > 120:  # 읽은 나쁜 후기가 아니라 전체 후기 수
                continue
            if f is not None and abs(f - q) > 1.1:
                out.append(f"{n}: 고장 비율 표 {f} ≠ 글 {q}")
        for m in re.finditer(r"(?:고장|파손|불량)(?:·[가-힣 ]+)?(?: 후기)?(?:가)?[^.%\d]{0,14}(?:\d+건)?\s*\(?(?:약 )?(\d+(?:\.\d+)?)%", txt):
            q = float(m.group(1))
            if f is not None and abs(f - q) > 1.1 and q not in (3.0, 10.0):
                out.append(f"{n}: 고장 비율 표 {f} ≠ 글 {q} ‹{m.group(0)[:30]}›")
        head = (p.get("table_head") or ["", "", "고장"])[2]
        if keep and f is not None and f > 10 and "%" in str(r.get("f")) and "효과" not in head:
            out.append(f"{n}: 남은 제품인데 고장 {f}%로 기준 10% 넘음")
        z = frac(r.get("fs"))
        if keep and z and z[0] < 10 and z[1] > 0:
            out.append(f"{n}: 나쁜 후기를 {z[0]}개만 읽었는데 고장 {z[1]}개 — 작은 표본 규칙으로는 보류")
        if keep and a is not None and a > 3 and "%" in str(r.get("b")):
            out.append(f"{n}: 남은 제품인데 나쁜 후기 {a}%로 기준 3% 넘음")
        if keep and f is None and re.search(r"고장|파손|누수|불량", txt) and not re.search(r"0건|0개|없", txt):
            out.append(f"{n}: 고장 이야기가 있는데 표에 비율이 없음 ‹{txt[:50]}›")
    return out


if __name__ == "__main__":
    want, bad = set(sys.argv[1:]), 0
    for f in sorted(glob.glob(str(ROOT / "data/pages/*.json")) + glob.glob(str(ROOT / "data/pending/*.json"))):
        p = json.load(open(f, encoding="utf-8"))
        if want and p["slug"] not in want:
            continue
        for x in check(p):
            bad += 1
            print(p["slug"], "|", x)
    print("어긋남", bad, "건")
