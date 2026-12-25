"""方針と券種に合わせた買い目。点数・順位・印は変えない。3連単は highpay.py で作る（ADR 0029）。"""

from itertools import combinations

from app.domain import Race, Strict
from app.scoring.engine import Scored, marks

TYPES = ["単勝", "複勝", "ワイド", "枠連", "馬連", "馬単", "3連複", "3連単", "WIN5"]
# 1日の予想で選べる券種は、3連単とWIN5だけ（利用者の決定）。
# ほかの券種の計算は、前に作った予想を読み直すために残す
DAY_TYPES = ["3連単", "WIN5"]
# 方針: (人気の下限, 上限)。
# 1日の予想は「大穴狙い」だけにする（利用者の決定）。手堅く・小穴狙い・中穴狙いは選べない。
# 前に作った予想に残る、ほかの方針の名前は、大穴狙いとして計算する（band を参照）
DAY_STYLE = "大穴狙い"
STYLES: dict[str, tuple[int, int]] = {DAY_STYLE: (10, 18)}
ORDERED = {"馬単", "3連単"}
# 穴狙いで、基本形だけになった理由（Ver.1.6。見送りにはしない）
NO_POPULARITY = "オッズの発表前のため、基本形だけ。穴馬はオッズの発表後に足す"
NO_HOLE = "方針に合う穴馬がいないため、基本形だけ"


def band(style: str) -> tuple[int, int]:
    """方針の人気の範囲。今は選べない方針（前の予想に残る名前）は、大穴狙いとして扱う。"""
    return STYLES.get(style, STYLES[DAY_STYLE])


class Line(Strict):
    type: str
    label: str
    combos: list[list[int]]


def holes(scored: list[Scored], pop: dict[int, int], cancelled: set[int], style: str) -> list[int]:
    """穴馬。評価9位以内で、人気が方針の範囲にある馬を最大2頭。条件はゆるめない。"""
    lo, hi = band(style)
    hit = [
        s for s in scored if s.rank <= 9 and s.umaban in pop and lo <= pop[s.umaban] <= hi and s.umaban not in cancelled
    ]
    return [s.umaban for s in sorted(hit, key=lambda s: (s.rank - pop[s.umaban], s.rank))[:2]]


def base_only_reason(scored: list[Scored], pop: dict[int, int], cancelled: set[int], style: str) -> str:
    """穴馬を足せない理由。足せるときは空。"""
    if not pop:
        return NO_POPULARITY
    return "" if holes(scored, pop, cancelled, style) else NO_HOLE


def race_lines(
    race: Race, scored: list[Scored], pop: dict[int, int], cancelled: set[int], style: str, types: list[str]
) -> tuple[list[Line], str]:
    """3連単とWIN5のほかの券種の（買い目, 見送る理由）。理由が空なら買う。前に作った予想を読み直すときだけ使う。"""
    m = marks(scored)
    h = m["◎"][0]
    if h in cancelled:
        return [], "◎が取消"
    # Ver.1.6：穴狙いは「基本形＋穴馬」。穴馬を選べないときは、基本形だけを買う
    hs = [u for u in holes(scored, pop, cancelled, style) if u != h]
    opp = [u for u in m["○"] + m["▲"] + m["△"] if u not in cancelled]
    top3 = opp[:3]
    second = opp[0] if opp else None
    if second is None:
        return [], "相手がいない"
    waku = {r.umaban: r.waku for r in race.active if r.umaban not in cancelled}
    n = len(waku)
    out: list[Line] = []

    def add(kind, label, combos):
        seen = []
        for c in combos:
            c = list(c) if kind in ORDERED else sorted(c)
            if kind != "枠連" and len(set(c)) != len(c):
                continue
            if c not in seen and not any(c in x.combos for x in out if x.type == kind):
                seen.append(c)
        if seen:
            out.append(Line(type=kind, label=label, combos=seen))

    def frames(pairs):
        fs = list(waku.values())
        res = []
        for a, b in pairs:
            x, y = waku.get(a), waku.get(b)
            if a == b or not x or not y or (x == y and fs.count(x) < 2):
                continue
            res.append((x, y))
        return res

    # 基本形：◎を軸に、上位の馬へ流す
    base = [(h, u) for u in top3 if u != h]
    for t in types:
        if t == "単勝" or (t == "複勝" and n >= 5):
            add(t, "◎", [[h]])
        elif t == "ワイド":
            add(t, "◎-相手", base[:2])
        elif t == "枠連" and n >= 9:
            add(t, "◎-相手", frames(base[:2]))
        elif t == "馬連":
            add(t, "◎-相手", base)
        elif t == "馬単":
            add(t, "◎→相手", base)
        elif t == "3連複":
            add(t, "◎軸", [(h, a, b) for a, b in combinations(opp, 2)])
    # 穴馬：◎○と組み合わせて足す。基本形と同じ組は、add が除く
    pairs = [(a, u) for u in hs for a in (h, second) if a != u]
    for t in types if hs else []:
        if t == "単勝" or (t == "複勝" and n >= 5):
            add(t, "穴馬", [[u] for u in hs])
        elif t == "ワイド":
            add(t, "◎○-穴馬", pairs)
        elif t == "枠連" and n >= 9:
            add(t, "◎○-穴馬", frames(pairs))
        elif t == "馬連":
            add(t, "◎○-穴馬", pairs)
        elif t == "馬単":
            add(t, "◎と穴馬の表裏", [x for u in hs for x in ((h, u), (u, h))])
        elif t == "3連複":
            add(t, "◎-穴馬-相手", [(h, u, x) for u in hs for x in opp if len({h, u, x}) == 3])
    return out, "" if out else "買える券種がない"


def win5_picks(legs: list[dict], style: str) -> list[list[int]]:
    """legs: scored, pop, cancelled, confidence。自信度が高なら1頭、ほかは2頭。"""
    picks = []
    for g in legs:
        order = [s.umaban for s in sorted(g["scored"], key=lambda s: s.rank) if s.umaban not in g["cancelled"]]
        p = order[:1] if g["confidence"] == "高" else order[:2]
        hs = holes(g["scored"], g["pop"], g["cancelled"], style)
        if hs and g["confidence"] != "高" and hs[0] not in p:
            p = [order[0], hs[0]]
        picks.append(sorted(p))
    return picks


def points(lines: list[Line]) -> int:
    return sum(len(x.combos) for x in lines)


def settle_lines(lines: list[dict], payouts: dict, cancelled: set[int], waku: dict[int, int], unit: int) -> dict:
    stake = refund = payout = hits = 0
    live: dict[int, int] = {}
    for u, w in waku.items():
        if u not in cancelled:
            live[w] = live.get(w, 0) + 1
    for x in lines:
        table = payouts.get(x["type"], {})
        for c in x["combos"]:
            stake += unit
            if x["type"] == "枠連":
                void = live.get(c[0], 0) < 2 if c[0] == c[1] else not (live.get(c[0]) and live.get(c[1]))
            else:
                void = bool(set(c) & cancelled)
            if void:
                refund += unit
                continue
            y = table.get("-".join(map(str, c)), 0)
            payout += y * unit // 100
            hits += y > 0
    return {
        "stake": stake,
        "refund": refund,
        "payout": payout,
        "profit": payout + refund - stake,
        "hit": hits > 0,
        "hits": hits,
    }
