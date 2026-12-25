"""これまでの計算式（docs/handoff/05_code/netkeiba_scorer.js）の移植。AIの採点と比べるために使う。

元のコードと同じく、過去5走だけを見て、血統と展開は全馬6点にする。
"""

from app.domain import Race, Run, Runner
from app.scoring.engine import Cell, Scored, norm_jockey, running_style


def _diff(x: Run) -> float:
    if x.margin is not None:
        return max(0, x.margin)
    return 0 if x.place == "1" else 9


def _point(x: Run) -> int:
    n = x.place_no or 99
    d = _diff(x)
    return 10 if n == 1 else 8 if d <= 0.2 else 7 if n <= 3 or d <= 0.5 else 5 if d <= 1 else 3


def _cell(runs: list[Run]) -> Cell:
    if not runs:
        return Cell(score=5, estimated=True)
    v = sum(map(_point, runs)) / len(runs)
    return Cell(score=round(min(7 if len(runs) == 1 else 10, v), 1))


def _jockey(r: Runner) -> Cell:
    rate = r.jockey_rate
    s = 4 if rate is None else 6 if rate >= 20 else 5 if rate >= 12 else 4 if rate >= 7 else 3
    me = norm_jockey(r.jockey)
    if r.recent and norm_jockey(r.recent[0].jockey) != me and rate is not None and r.prev_jockey_rate is not None:
        s += (rate > r.prev_jockey_rate + 3) - (rate < r.prev_jockey_rate - 3)
    s += any(x.place_no and x.place_no <= 3 and norm_jockey(x.jockey) == me for x in r.recent[:5])
    return Cell(score=max(3, min(8, s)), estimated=rate is None)


def _weight(race: Race, r: Runner) -> Cell:
    pool = [x.weight for x in race.active if x.weight is not None]
    if "ハンデ" not in race.weight_rule or r.weight is None:
        return Cell(score=6)
    d = r.weight - sum(pool) / len(pool)
    return Cell(score=8 if d <= -2 else 7 if d <= -1 else 6 if d <= 0 else 5 if d <= 1 else 4)


def score_formula(race: Race) -> list[Scored]:
    out = []
    for r in race.active:
        runs = [x for x in r.recent[:5] if x.started and x.surface == race.surface]
        course = [x for x in runs if x.venue == race.venue]
        grade = max(
            [{"GI": 3, "GII": 2, "GIII": 2, "L": 1, "OP": 1}.get(x.grade, 0) for x in r.recent[:5] if _diff(x) <= 0.5],
            default=0,
        )
        cells = {
            "馬場": _cell(runs),
            "コース": _cell(course),
            "距離": _cell([x for x in runs if x.distance == race.distance]),
            "斤量": _weight(race, r),
            "血統": Cell(score=6, estimated=True),
            "騎手": _jockey(r),
            "展開枠": Cell(score=6),
            "格": Cell(score=grade),
        }
        s = Scored(
            umaban=r.umaban,
            name=r.name,
            cells=cells,
            total=round(sum(c.score for c in cells.values()), 1),
            style=running_style(r),
            estimated_count=sum(c.estimated for c in cells.values()),
        )
        tie = min([_diff(x) for x in course if x.distance == race.distance], default=9)
        out.append(((-s.total, tie, -(r.jockey_rate or 0), s.umaban), s))
    out.sort(key=lambda x: x[0])
    for i, (_, s) in enumerate(out, 1):
        s.rank = i
    return [s for _, s in out]
