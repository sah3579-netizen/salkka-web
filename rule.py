"""거르는 기준 ② (2026-12-25 사용자 결정, 우편함 672행)

고장 후기 수 ÷ 그 판매처의 전체 후기 수 × 1,000 이 2를 넘으면 뺌.
- 고장 후기가 1건뿐이면 그것만으로는 빼지 않음
- 쿠팡과 네이버에 같은 모델이 있으면 따로 셈하고, 하나라도 넘으면 뺌
- 나쁜 후기를 다 읽지 않았으면 읽은 비율만큼 늘려 셈하고 '약'을 붙임

비교표 한 줄(bs '전체 6,864개 중 123개', fs '49개 중 4개')에서 셈해요. 글로 못 읽는 줄은 nums에 [전체 후기, 나쁜 후기, 읽은 것, 고장]을 적어요.
"""
import re

LIMIT = 2.0


def _n(s):
    return int(s.replace(",", ""))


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
    """표에 보일 값. 셈할 수 없으면 None. rate 셈한 값, text '약 1.5개', one 1건뿐이라 이 기준으로 안 뺌, over 기준을 넘음"""
    t, bad, rd, fl = nums(r)
    if not t or fl is None:
        return None
    grow = bool(rd) and bool(bad) and bad > rd and fl > 0
    rate = fl * (bad / rd if grow else 1) / t * 1000
    fs, bs = r.get("fs") or "", r.get("bs") or ""
    approx = grow or (fl > 0 and bool(re.search(r"약 |~", fs)))
    least = fl > 0 and ("이상" in fs or "넘음" in bs)
    num = "0" if not fl else f"{rate:.2f}" if abs(rate - LIMIT) < 0.05 else f"{max(rate, 0.1):.1f}"
    one = fl == 1 and rate > LIMIT
    text = "1건뿐" if one else ("약 " if approx and not least else "") + num + "개" + (" 이상" if least else "")
    return {"rate": rate, "num": num, "text": text, "one": one, "over": rate > LIMIT and fl >= 2, "fail": fl, "read": rd, "bad": bad, "total": t, "grow": grow}


def sub(r):
    """표의 작은 글: '읽은 49개 중 4개'"""
    fs = (r.get("fs") or "").strip()
    k = per1k(r)
    if k and k["read"] and k["bad"] and k["read"] < k["bad"] and re.match(r"\d", fs):
        return "읽은 " + fs
    return fs
