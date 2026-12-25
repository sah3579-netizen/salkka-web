"""거르는 기준 ② (2026-12-25 사용자 결정, 우편함 672행. 다 못 읽었을 때 셈하는 법은 같은 날 13:38에 고침, 677행)

고장 후기 수 ÷ 그 판매처의 전체 후기 수 × 1,000 이 2를 넘으면 뺌.
- 고장 후기가 1건뿐이면 그것만으로는 빼지 않음
- 쿠팡과 네이버에 같은 모델이 있으면 따로 셈하고, 하나라도 넘으면 뺌
- 나쁜 후기를 다 읽지 않았으면
  · 네이버(별점 낮은 순으로 읽음): 읽은 비율만큼 늘려 셈하고 '약'
  · 쿠팡(글이 긴 후기부터 보여 줘서 비율로 늘리면 부풀려짐): 읽은 것만 셈
      읽은 것만으로 2를 넘으면 뺌 → '6.0개 이상'
      같은 비율로 늘려도 2를 안 넘으면 남김 → '0.6~1.5개'(읽은 것만 ~ 늘린 값)
      그 사이면 보류 → '1.9개 이상', 표에는 '44개 덜 읽음'

비교표 한 줄(bs '전체 6,864개 중 123개', fs '49개 중 4개')에서 셈해요. 글로 못 읽는 줄은 nums에 [전체 후기, 나쁜 후기, 읽은 것, 고장]을 적어요.
표를 쓰기 전에 mark(p)를 한 번 불러 줄마다 쿠팡·네이버를 적어 둬요.
"""
import re

LIMIT = 2.0


def _n(s):
    return int(s.replace(",", ""))


def fmt(x):
    if abs(x - LIMIT) < 0.05:  # 경계에서는 자리를 더 보여 줌(2.0048 → 2.005)
        s = f"{x:.2f}"
        return f"{x:.3f}" if s == f"{LIMIT:.2f}" and x != LIMIT else s
    return f"{max(x, 0.1):.1f}"


def mark(p):
    """줄마다 후기를 읽은 곳: 'n' 네이버 · 'c' 쿠팡"""
    s0 = p.get("source_label") or ""
    d = "n" if "네이버" in s0 and "쿠팡" not in s0 else "c"
    for r in p.get("table") or []:
        s = r.get("bs") or ""
        r["src"] = "c" if "쿠팡" in s else "n" if "네이버" in s else d
    return p


def nums(r):
    """(전체 후기, 나쁜 후기, 읽은 나쁜 후기, 고장 후기) — 모르면 None"""
    if r.get("nums"):
        return tuple(r["nums"])
    bs, fs = r.get("bs") or "", r.get("fs") or ""
    a = re.search(r"(\d[\d,]*)개 중 (?:약 |1~2점 )*(\d[\d,]*)개", bs)
    b = re.search(r"(\d[\d,]*)개 중 (?:적어도 |약 |최소 )*(\d[\d,]*)(?:~\d+)?개", fs)
    t, bad = (_n(a[1]), _n(a[2])) if a else (None, None)
    rd, fl = (_n(b[1]), _n(b[2])) if b else (0, 0) if bad == 0 else (None, None)
    return t, bad, rd, fl


def per1k(r):
    """표에 보일 값. 셈할 수 없으면 None.
    text 보일 글 · over 기준을 넘음 · hold 덜 읽어서 판단 못 함 · one 1건뿐이라 이 기준으로 안 뺌 · lo 읽은 것만 센 값 · hi 읽은 비율로 늘린 값 · says 글에 써도 되는 숫자"""
    t, bad, rd, fl = nums(r)
    if not t or fl is None:
        return None
    fs, bs = r.get("fs") or "", r.get("bs") or ""
    grow = bool(rd) and bool(bad) and bad > rd and fl > 0
    lo = fl / t * 1000
    hi = lo * bad / rd if grow else lo
    least = fl > 0 and ("이상" in fs or "넘음" in bs)
    hold = False
    if grow and r.get("src", "c") == "c":
        rate, num, one = lo, fmt(lo), False
        if lo > LIMIT and fl >= 2:
            text = num + "개 이상"
        elif hi <= LIMIT and not least:
            text = f"{num}~{fmt(hi)}개" if fmt(hi) != num else num + "개"
        else:
            text, hold = num + "개 이상", True
    else:
        rate = hi
        num = "0" if not fl else fmt(rate)
        one = fl == 1 and rate > LIMIT
        approx = grow or (fl > 0 and bool(re.search(r"약 |~", fs)))
        text = "1건뿐" if one else ("약 " if approx and not least else "") + num + "개" + (" 이상" if least else "")
        rng = re.search(r"개 중 (\d[\d,]*)~(\d[\d,]*)개", fs)  # '36개 중 4~5개' → 0.5~0.7개
        if rng and not grow and not one:
            hi = _n(rng[2]) / t * 1000
            text = f"약 {round((lo + hi) / 2)}개" if lo >= 10 else f"{num}~{fmt(hi)}개" if fmt(hi) != num else f"약 {num}개"
    return {"rate": rate, "num": num, "text": text, "one": one, "over": rate > LIMIT and fl >= 2, "hold": hold, "fail": fl, "read": rd, "bad": bad, "total": t,
            "grow": grow, "lo": lo, "hi": hi, "says": {num, fmt(hi)} if "~" in text else {num}}


def sub(r):
    """표의 작은 글: '읽은 49개 중 4개'"""
    fs = (r.get("fs") or "").strip()
    k = per1k(r)
    if k and k["read"] and k["bad"] and k["read"] < k["bad"] and re.match(r"\d", fs):
        return "읽은 " + fs
    return fs
