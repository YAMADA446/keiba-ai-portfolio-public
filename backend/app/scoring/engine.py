"""Ver.1.4 の採点。AIもDBも使わない純粋な関数だけを置く。"""

import math

from pydantic import Field

from app.domain import Race, Record, Run, Runner, Strict


class Judgment(Strict):
    """AIが付ける4項目。"""

    umaban: int
    going: float = Field(ge=0, le=10)
    course: float = Field(ge=0, le=10)
    distance: float = Field(ge=0, le=10)
    pedigree: float = Field(ge=0, le=10)
    pedigree_estimated: bool = True
    reason: str = ""


class Cell(Strict):
    score: float
    estimated: bool = False
    note: str = ""


class Scored(Strict):
    umaban: int
    name: str
    cells: dict[str, Cell]
    total: float
    rank: int = 0
    style: str = "不明"
    estimated_count: int = 0
    reason: str = ""


def record_cell(score: float, rec: Record | None, debut: bool) -> Cell:
    if debut:
        return Cell(score=5, estimated=True, note="新馬戦")
    if rec is None:
        return Cell(score=5, estimated=True, note="データ不足")
    if rec.starts == 0:
        return Cell(score=5, estimated=True, note="0戦")
    if rec.starts == 1:
        return Cell(score=min(score, 7), note="1戦のみ（上限7点）")
    return Cell(score=score)


def weight_cell(race: Race, r: Runner) -> Cell:
    rule = race.weight_rule
    if any(x in rule for x in ("定量", "馬齢")):
        return Cell(score=6)
    if r.weight is None:
        return Cell(score=6, estimated=True, note="斤量未取得")
    pool = [x for x in race.active if x.weight is not None]
    if "ハンデ" in rule:
        diff = r.weight - sum(x.weight for x in pool) / len(pool)
        s = 8 if diff <= -2 else 7 if diff <= -1 else 4 if diff >= 2 else 5 if diff >= 1 else 6
        return Cell(score=s, note=f"平均との差{diff:+.1f}kg")
    if "別定" in rule:

        def group(x: Runner):
            return x.sex == "牝", min(x.age, 4)

        same = [x.weight for x in pool if group(x) == group(r)]
        diff = r.weight - min(same)
        return Cell(score=max(3, 6 - math.floor(diff + 1e-9)), note=f"同区分の最軽量との差{diff:.1f}kg")
    return Cell(score=6, estimated=True, note="斤量規定が未取得")


def norm_jockey(name: str | None) -> str:
    """減量記号と空白を除く。"""
    return "".join(c for c in (name or "") if c not in "▲△☆◇★ 　")


def jockey_cell(race: Race, r: Runner) -> Cell:
    est, notes = False, []
    rate = r.jockey_rate
    if rate is None:
        s, est = 4, True
        notes.append("勝率未取得")
    else:
        s = 6 if rate >= 20 else 5 if rate >= 12 else 4 if rate >= 7 else 3
    if race.grade in ("GI", "GII", "GIII"):
        if r.jockey_graded_wins is None:
            notes.append("重賞勝利数未取得")
        elif r.jockey_graded_wins > 0:
            s += 1
            notes.append("本年重賞勝ち+1")
    me = norm_jockey(r.jockey)
    if any(norm_jockey(x.jockey) == me and x.place_no and x.place_no <= 3 for x in r.recent[:5]):
        s += 1
        notes.append("3着以内の騎乗+1")
    if r.prev_jockey and norm_jockey(r.prev_jockey) != me:
        if rate is None or r.prev_jockey_rate is None:
            est = True
            notes.append("乗り替わり比較不可")
        elif rate != r.prev_jockey_rate:
            d = 1 if rate > r.prev_jockey_rate else -1
            s += d
            notes.append(f"乗り替わり{d:+d}")
    return Cell(score=max(3, min(8, s)), estimated=est, note="、".join(notes))


def running_style(r: Runner) -> str:
    known = [x for x in r.recent[:5] if x.corner4 is not None]
    if not known:
        return "不明"
    if sum(x.corner4 <= 4 for x in known) * 2 > len(known):
        return "逃げ・先行"
    sized = [x.corner4 / x.field_size for x in known if x.field_size]
    if not sized:
        return "不明"
    return "差し" if sum(sized) / len(sized) <= 2 / 3 else "追込"


def pace_cell(race: Race, r: Runner, style: str, front_count: int) -> Cell:
    opening = race.surface == "芝" and race.meeting_day in (1, 2) and race.going in ("良", "稍重")
    if not opening:
        return Cell(score=6, note="脚質差なし")
    if style == "不明":
        return Cell(score=6, estimated=True, note="脚質不明")
    s = {"逃げ・先行": 9, "差し": 6, "追込": 3}[style]
    if style == "逃げ・先行":
        if r.waku and r.waku <= 3:
            s += 1
        if front_count >= 4:
            s -= 1
    elif r.waku and r.waku >= 7:
        s -= 1
    if len(race.active) >= 16 and r.umaban == max(x.umaban for x in race.active):
        s -= 1
    return Cell(score=max(0, min(10, s)))


GRADE_POINTS = {"GI": 3, "GII": 2, "GIII": 2, "L": 1, "OP": 1}


def grade_cell(r: Runner) -> Cell:
    best, note = 0, ""
    for x in [*r.grade_runs, *r.recent]:
        p = GRADE_POINTS.get(x.grade, 0)
        if p > best and x.margin is not None and x.margin <= 0.5 + 1e-9:
            best, note = p, f"{x.race_name} {x.place}着"
    return Cell(score=best, estimated=not r.grade_complete, note=note)


def _best_margin(runs: list[Run], race: Race, with_class: bool) -> float:
    ms = [
        x.margin
        for x in runs
        if x.margin is not None
        and x.venue == race.venue
        and x.surface == race.surface
        and x.distance == race.distance
        and (not with_class or (x.grade or x.class_name) == (race.grade or race.class_name))
    ]
    return min(ms, default=math.inf)


LABELS = ["馬場", "コース", "距離", "斤量", "血統", "騎手", "展開枠", "格"]


def score_race(race: Race, judgments: list[Judgment]) -> list[Scored]:
    js = {j.umaban: j for j in judgments}
    runners = race.active
    missing = {r.umaban for r in runners} - set(js)
    if missing:
        raise ValueError(f"AIの判断がない馬番: {sorted(missing)}")
    styles = {r.umaban: running_style(r) for r in runners}
    fronts = sum(s == "逃げ・先行" for s in styles.values())
    out: list[tuple[Scored, Runner]] = []
    for r in runners:
        j = js[r.umaban]
        cells = {
            "馬場": record_cell(j.going, r.going_record, race.is_debut),
            "コース": record_cell(j.course, r.course_record, race.is_debut),
            "距離": record_cell(j.distance, r.distance_record, race.is_debut),
            "斤量": weight_cell(race, r),
            "血統": Cell(score=j.pedigree, estimated=j.pedigree_estimated),
            "騎手": jockey_cell(race, r),
            "展開枠": pace_cell(race, r, styles[r.umaban], fronts),
            "格": grade_cell(r),
        }
        if race.is_debut:
            cells["調教"] = Cell(score=4, estimated=True, note="調教評価は未収集")
        out.append(
            (
                Scored(
                    umaban=r.umaban,
                    name=r.name,
                    cells=cells,
                    total=round(sum(c.score for c in cells.values()), 2),
                    style=styles[r.umaban],
                    estimated_count=sum(c.estimated for c in cells.values()),
                    reason=j.reason,
                ),
                r,
            )
        )

    def order(item):
        s, r = item
        runs = r.career or r.recent
        # 過去走の着差は recent / grade_runs にしかないことがある
        runs = [*r.recent, *r.grade_runs, *runs]
        return (
            -s.total,
            _best_margin(runs, race, True),
            _best_margin(runs, race, False),
            -(r.jockey_rate if r.jockey_rate is not None else -1),
            -s.cells["血統"].score,
            s.umaban,
        )

    out.sort(key=order)
    for i, (s, _) in enumerate(out, 1):
        s.rank = i
    return [s for s, _ in out]


def marks(scored: list[Scored]) -> dict[str, list[int]]:
    u = [s.umaban for s in sorted(scored, key=lambda s: s.rank)]
    return {"◎": u[:1], "○": u[1:2], "▲": u[2:3], "△": u[3:5], "☆": u[5:6], "注": u[6:8]}
