"""順位が確定した後の処理（★・自信度・買い目・予算）。点数と印は変えない。"""

from app.domain import Race, Strict
from app.scoring.engine import Scored, marks

Ticket = tuple[int, int, int]
MAX_AMOUNT = 2900  # 1レースの上限。超える追加枠は入れない


class Star(Strict):
    umaban: int
    rank: int
    popularity: int
    gap: int


class Plan(Strict):
    confidence: str
    confidence_reason: str
    stars: list[Star]
    thin_popular: list[int]  # ◎○▲のうち人気薄
    warnings: list[str]
    popularity_gap: list[Star]
    groups: list[dict]
    tickets: list[Ticket]
    points: int
    amount: int
    skip: bool
    skip_reason: str = ""


def pick_stars(scored: list[Scored], popularity: dict[int, int]) -> tuple[list[Star], list[int], list[Star]]:
    gaps = [
        Star(umaban=s.umaban, rank=s.rank, popularity=popularity[s.umaban], gap=popularity[s.umaban] - s.rank)
        for s in scored
        if s.umaban in popularity
    ]
    hit = [g for g in gaps if g.rank <= 9 and g.gap >= 5]
    thin = [g.umaban for g in hit if g.rank <= 3]
    stars = sorted((g for g in hit if g.rank > 3), key=lambda g: (-g.gap, g.rank))[:2]
    return stars, thin, gaps


def confidence(scored: list[Scored], popularity: dict[int, int]) -> tuple[str, str, list[str]]:
    o = sorted(scored, key=lambda s: s.rank)
    diff = o[0].total - o[1].total if len(o) > 1 else 0
    level = "高" if diff >= 7 else "中" if diff >= 3 else "低"
    reason, warns = f"◎と2位の差 {diff:g}点", []
    for s in o:
        if popularity.get(s.umaban, 99) <= 2 and s.rank >= 7:
            warns.append(f"{popularity[s.umaban]}番人気の{s.umaban}番が評価{s.rank}位。データ欠落の可能性")
    return level, reason, warns


def _expand(a, b, c) -> list[Ticket]:
    return [(x, y, z) for x in a for y in b for z in c if len({x, y, z}) == 3]


def honmei_first(scored: list[Scored], cancelled: set[int] | None = None) -> list[Ticket]:
    """比べるための形：◎を1着に固定し、2・3着に評価2〜5位を置く（12点）。買い目には使わない。"""
    u = [s.umaban for s in sorted(scored, key=lambda s: s.rank)]
    return [t for t in _expand(u[:1], u[1:5], u[1:5]) if not set(t) & (cancelled or set())]


def build_plan(
    race: Race,
    scored: list[Scored],
    popularity: dict[int, int] | None,
    cancelled: set[int] | None = None,
    second_hole: bool = False,
) -> Plan:
    pop, cancelled = popularity or {}, cancelled or set()
    m = marks(scored)
    stars, thin, gaps = pick_stars(scored, pop)
    stars = [s for s in stars if s.umaban not in cancelled]
    level, reason, warns = confidence(scored, pop)
    if not pop:
        warns.append("★：人気データなし")
    h, o, b, tri, note = m["◎"], m["○"], m["▲"], m["△"], m["注"]
    tail = m["☆"]
    star = next((s.umaban for s in stars if s.umaban not in tri), None)
    if star is not None:
        tail = [star]
    opp = o + b + tri[:1]
    groups = [("基本（◎1着）", h, opp, o + b + tri + tail)]
    if level == "高":
        groups.append(("裏（◎2着）", o, h, b + tri))
    else:
        groups.append(("裏（◎2着）", opp, h, o + b + tri))
    groups.append(("◎3着", o + b, o + b, h))
    # 点数・印は変えず、買い目だけで1〜2番人気の低評価馬を押さえる
    rank = {s.umaban: s.rank for s in scored}
    for u in sorted((u for u in pop if pop[u] <= 2 and rank.get(u, 0) >= 7), key=lambda u: pop[u]):
        groups.append(("人気押さえ枠", [u], h, o + b + tri))
    if second_hole and note:
        groups.append(("2着穴枠", h, note, opp))
    out, seen, tickets = [], set(), []
    for label, x, y, z in groups:
        ts = [t for t in _expand(x, y, z) if t not in seen and not set(t) & cancelled]
        if (len(tickets) + len(ts)) * 100 > MAX_AMOUNT:
            continue
        seen.update(ts)
        tickets += ts
        out.append(
            {
                "label": label,
                "first": sorted(x),
                "second": sorted(y),
                "third": sorted(z),
                "points": len(ts),
                "amount": len(ts) * 100,
            }
        )
    amount = len(tickets) * 100
    assert len(set(tickets)) == len(tickets) and amount <= MAX_AMOUNT, "買い目の検算に失敗"
    # 新馬戦と障害も買う（Ver.1.7。ADR 0014）
    skip, why = (False, "") if tickets else (True, "買い目なし")
    return Plan(
        confidence=level,
        confidence_reason=reason,
        stars=stars,
        thin_popular=thin,
        warnings=warns,
        popularity_gap=gaps,
        groups=out,
        tickets=tickets,
        points=len(tickets),
        amount=amount,
        skip=skip,
        skip_reason=why,
    )
