"""3連単10万円以上を狙う買い目と、レースの選び方（ADR 0029）。点数・順位・印は変えない。

単勝オッズから、3連単のすべての組の配当を見積もる。採点が済んだ後にだけ使う。
"""

from functools import lru_cache
from itertools import permutations

from pydantic import Field

from app.domain import Strict
from app.scoring.bets import Ticket
from app.scoring.daybets import Line
from app.scoring.engine import Scored

TARGET = 100_000  # 狙う配当（3連単、100円あたり）
# 買う組の予想配当の下限。見積もりは実際と3割ほどずれるので、TARGET より高くする。
# 2023年以降の結果では、予想15万〜20万円の組の92%が、実際に10万円以上だった（10万〜15万円の組は66%）
FLOOR = 150_000
MIN_CHANCE = 0.3  # 10万円以上になる見込みが、これより低いレースは買わない（全レースの平均は約22%）
POINTS = 16  # 1レースの点数。予算5,000円で3レース買える
MAX_RANK = 8  # 使う馬の評価順位。印（注まで）が付く馬と同じ
PAYBACK = 72.5  # 3連単の払戻率（100円あたりの円）
# 2着・3着は、1着よりも人気の差が出にくい。2016〜2022年の結果に合わせた値
SECOND, THIRD = 0.8, 0.7

LABEL = "10万円以上狙い"
NO_ODDS = "オッズの発表前のため、配当を見積もれない"
LOW_CHANCE = f"10万円以上になる見込みが{MIN_CHANCE:.0%}未満"
NO_COMBO = "10万円以上になりそうな組がない"
OVER_BUDGET = "予算を超えるため見送り"


class Bets(Strict):
    chance: float | None = None  # 3連単が10万円以上になる見込み。オッズがなければ None
    lines: list[Line] = Field(default_factory=list)
    expected: list[int] = Field(default_factory=list)  # 買う組の予想配当の [最低, 最高]
    skip_reason: str = ""


@lru_cache(maxsize=128)
def _estimates(odds: tuple[tuple[int, float], ...]) -> dict[Ticket, float]:
    # 答えを使い回すので、返した表を書き換えない
    first = {u: 1 / o for u, o in odds}
    total = sum(first.values())
    second = {u: p**SECOND for u, p in first.items()}
    third = {u: p**THIRD for u, p in first.items()}
    all2, all3 = sum(second.values()), sum(third.values())
    out = {}
    for a, b, c in permutations(first, 3):
        p = first[a] / total * second[b] / (all2 - second[a]) * third[c] / (all3 - third[a] - third[b])
        out[(a, b, c)] = PAYBACK / p
    return out


def estimates(odds: dict[int, float]) -> dict[Ticket, float]:
    """3連単の組ごとの予想配当（100円あたりの円）。"""
    return _estimates(tuple(sorted((u, o) for u, o in odds.items() if o > 0)))


def chance(odds: dict[int, float]) -> float:
    """このレースの3連単が10万円以上になる見込み（0〜1）。"""
    return sum(PAYBACK / yen for yen in estimates(odds).values() if yen >= TARGET)


def race_bets(scored: list[Scored], odds: dict[int, float], cancelled: set[int]) -> Bets:
    """評価8位以内の馬で、予想配当が15万円以上の組を、当たりやすい順に買う。"""
    live = {u: o for u, o in odds.items() if u not in cancelled}
    if not live:
        return Bets(skip_reason=NO_ODDS)
    hope = chance(live)
    if hope < MIN_CHANCE:
        return Bets(chance=hope, skip_reason=LOW_CHANCE)
    use = {s.umaban for s in scored if s.rank <= MAX_RANK}
    found = sorted((yen, combo) for combo, yen in estimates(live).items() if yen >= FLOOR and use.issuperset(combo))
    if not found:
        return Bets(chance=hope, skip_reason=NO_COMBO)
    chosen = found[:POINTS]
    return Bets(
        chance=hope,
        lines=[Line(type="3連単", label=LABEL, combos=[list(combo) for _, combo in chosen])],
        expected=[round(chosen[0][0]), round(chosen[-1][0])],
    )


def apply_budget(items: list[dict], budget: int) -> list[dict]:
    """items: key, amount, chance, skip, skip_reason。見込みの高いレースから買い、入らないレースは丸ごと見送る。"""
    items = [dict(i) for i in items]
    for i in sorted((i for i in items if not i["skip"]), key=lambda i: (-(i["chance"] or 0), i["key"])):
        if i["amount"] <= budget:
            budget -= i["amount"]
        else:
            i["skip"], i["skip_reason"] = True, OVER_BUDGET
    return items
