"""한 페이지 안에서 숫자가 서로 어긋나는지 보는 검사 (비교표 ↔ 뺀 이유 ↔ 남은 제품 글).
쓰는 법: python3 scripts/check_numbers.py [slug …]   어긋난 줄만 나와요. 아무것도 안 나오면 통과.
"""
import glob
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import rule  # 거르는 기준 ②(후기 1,000개당 고장 2개)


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
    rule.mark(p)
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
        k = None if p.get("metric") == "share" else rule.per1k(r)
        if keep and k and k["over"]:
            out.append(f"{n}: 남은 제품인데 고장이 1,000개당 {k['num']}개로 기준 2개를 넘음")
        if k and k["hold"] and (keep or (re.search(r"많음$|^잘 떨어짐$", r.get("vs") or "") and not str(r.get("v", "")).startswith("➖") and not (a is not None and a > 3))):
            out.append(f"{n}: 나쁜 후기 {k['bad']}개 중 {k['read']}개만 읽어 {k['lo']:.2f}~{k['hi']:.2f}개 사이라 '➖ 보류 · {k['bad'] - k['read']}개 덜 읽음'이어야 함")
        elif not keep and k and not k["over"] and re.search(r"(?:고장|불량|안 마름|찢어짐|파손|효과 없음) 많음$|^잘 떨어짐$", r.get("vs") or "") and not (a is not None and a > 3):
            out.append(f"{n}: 뺀 까닭이 고장인데 1,000개당 {k['text']}라 기준을 안 넘음 ‹{r.get('vs')}›")
        for m in re.finditer(r"1,000개당 (약 )?(\d+(?:\.\d+)?)개", txt):  # 제품 글에 적은 값이 표와 같은지
            if k and m.group(2) not in {"2"} | k["says"] and not re.search(r"쿠팡|네이버", txt[max(0, m.start() - 60):m.end() + 40]) and not re.search(r"넣어도|세도|세면", txt[max(0, m.start() - 6):m.start()]):
                out.append(f"{n}: 1,000개당 값 표 {k['num']} ≠ 글 {m.group(2)}")
        if keep and a is not None and a > 3 and "%" in str(r.get("b")):
            out.append(f"{n}: 남은 제품인데 나쁜 후기 {a}%로 기준 3% 넘음")
        if keep and f is None and re.search(r"고장|파손|누수|불량", txt) and not re.search(r"0건|0개|없", txt):
            out.append(f"{n}: 고장 이야기가 있는데 표에 비율이 없음 ‹{txt[:50]}›")
    tot = {}
    for r in T:  # 같은 제품의 전체 후기 N개를 말하면서 나쁜 후기 수를 다르게 적은 글(12/25 허브: 40개와 41개)
        k = rule.per1k(r)
        if k and k["total"] >= 100 and k["bad"] is not None:
            tot.setdefault(k["total"], set()).update({k["bad"], k["read"], k["fail"]} | ({frac(r["bs"])[1]} if frac(r.get("bs")) else set()))
    for path, x in texts({k: v for k, v in p.items() if k != "sources"}):
        for m in re.finditer(r"(\d[\d,]*)개(?: 중| 가운데) (?:약 |1~2점이? ?|낮은 별점(?: 후기)?(?:은|는)? ?|나쁜 후기(?:는|가)? ?)*(\d[\d,]*)개", x):
            n, b = (int(z.replace(",", "")) for z in m.groups())
            if n in tot and b not in tot[n]:
                out.append(f"전체 {n:,}개 중 나쁜 후기는 {sorted(tot[n])}인데 글은 {b}개 ‹{x[max(0, m.start() - 10):m.end() + 14]}› {path}")
    if p.get("kind") != "tiers" and p.get("metric") != "share":  # 쪽 전체 글의 '1,000개당 N개'가 표에 있는 값인지
        ks = [k for k in (rule.per1k(r) for r in T) if k]
        have = {"2"}.union(*(k["says"] for k in ks))
        if len(p.get("table_head") or []) > 3 and p["table_head"][3].startswith("1,000개당"):  # 넷째 칸도 1,000개당 값인 표(예: 안 빨림)
            have |= {z for r in T for z in re.findall(r"\d+(?:\.\d+)?", str(r.get("v") or ""))}
        for path, x in texts({k: v for k, v in p.items() if k not in ("table", "sources")}):
            if "10%를 넘" in x or "10%보다" in x or "기준 10%" in x:
                out.append(f"옛 기준(고장 10%)이 남음 ‹{x[:60]}› {path}")
            for m in re.finditer(r"1,000개당(?:[^.]|\.(?=\d)){0,160}", x):  # 소수점은 문장 끝이 아님(12/25 고침: 전에는 1.5개의 점에서 끊겨 못 봄)
                for z in re.finditer(r"(?<![\d,~.])(\d+\.\d+)개", m.group(0)):
                    v, at = z.group(1), m.start() + z.start()
                    b0 = max([i.end() for i in re.finditer(r"(?<!\d)\.\s|요\.\s", x[:at])] + [0])  # 그 문장만 봄
                    if ks and v not in have and not re.search(r"쿠팡(?!에서 많이)|네이버(?!에서 후기)|넣어도|빼고 세도", x[b0:at + 15]):
                        out.append(f"표에 없는 값 1,000개당 {v}개 ‹{m.group(0)[:50]}› {path}")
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
