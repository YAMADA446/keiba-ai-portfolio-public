import pytest
from app.domain import Record
from app.scoring.bets import build_plan, pick_stars
from app.scoring.engine import (
    grade_cell,
    jockey_cell,
    marks,
    pace_cell,
    record_cell,
    running_style,
    score_race,
    weight_cell,
)
from helpers import mk_j, mk_race, mk_run, mk_runner


@pytest.mark.parametrize("rate,exp", [(20, 6), (19.9, 5), (12, 5), (11.9, 4), (7, 4), (6.9, 3), (None, 4)])
def test_jockey_base(rate, exp):
    r = mk_runner(1, jockey_rate=rate)
    c = jockey_cell(mk_race([r]), r)
    assert c.score == exp and c.estimated == (rate is None)


def test_jockey_adjust_and_clamp():
    r = mk_runner(
        1,
        jockey="▲武 豊",
        jockey_rate=21,
        jockey_graded_wins=2,
        prev_jockey="別人",
        prev_jockey_rate=5,
        recent=[mk_run(place="8", jockey="別人"), mk_run(place="2", jockey="武豊")],
    )
    assert jockey_cell(mk_race([r], grade="GI"), r).score == 8
    r2 = mk_runner(1, jockey_rate=5, prev_jockey="x", prev_jockey_rate=15)
    assert jockey_cell(mk_race([r2]), r2).score == 3
    r3 = mk_runner(1, prev_jockey="x", prev_jockey_rate=None)
    assert jockey_cell(mk_race([r3]), r3).estimated


@pytest.mark.parametrize("w,exp", [(55, 6), (56, 5), (57, 4), (58, 3), (60, 3)])
def test_weight_betsutei(w, exp):
    rs = [
        mk_runner(1, weight=55),
        mk_runner(2, weight=w),
        mk_runner(3, age=3, weight=53),
        mk_runner(4, sex="牝", weight=50),
    ]
    race = mk_race(rs, weight_rule="別定")
    assert weight_cell(race, rs[1]).score == exp
    assert weight_cell(race, rs[2]).score == 6 and weight_cell(race, rs[3]).score == 6


@pytest.mark.parametrize("w,exp", [(54, 8), (55, 7), (56, 6), (57, 5), (58, 4)])
def test_weight_handicap(w, exp):
    rs = [mk_runner(1, weight=w), mk_runner(2, weight=112 - w)]
    assert weight_cell(mk_race(rs, weight_rule="ハンデ"), rs[0]).score == exp


def test_records():
    assert record_cell(9, Record(first=1), False).score == 7
    assert record_cell(9, Record(), False).score == 5
    assert record_cell(9, None, False).estimated
    assert record_cell(9, Record(first=2), False).score == 9


def test_pace_only_opening_turf():
    r = mk_runner(1, waku=1, recent=[mk_run(corner4=1, field_size=16)] * 3)
    assert pace_cell(mk_race([r]), r, running_style(r), 1).score == 6
    t = mk_race([r], surface="芝", meeting_day=1)
    assert pace_cell(t, r, "逃げ・先行", 3).score == 10 and pace_cell(t, r, "逃げ・先行", 4).score == 9
    assert pace_cell(mk_race([r], surface="芝", meeting_day=3), r, "逃げ・先行", 1).score == 6


def test_grade_best_one():
    r = mk_runner(
        1, grade_runs=[mk_run(grade="GIII", margin=0.5, place="3"), mk_run(grade="GI", margin=0.6, place="4")]
    )
    assert grade_cell(r).score == 2


def test_tie_break_and_cancel():
    rs = [
        mk_runner(1),
        mk_runner(2, recent=[mk_run(margin=0.2, place="2", class_name="2勝クラス")]),
        mk_runner(3, cancelled=True),
    ]
    s = score_race(mk_race(rs), [mk_j(1), mk_j(2)])
    assert [x.umaban for x in s] == [2, 1]
    with pytest.raises(ValueError):
        score_race(mk_race(rs), [mk_j(1)])


def field(gap, n=12):
    rs = [mk_runner(i) for i in range(1, n + 1)]
    # 1位と2位の差が gap、以降は1点差
    return mk_race(rs), score_race(mk_race(rs), [mk_j(i, 36 if i == 1 else 38 - gap - i) for i in range(1, n + 1)])


@pytest.mark.parametrize("gap,level,base", [(2, "低", 23), (3, "中", 23), (6, "中", 23), (7, "高", 17)])
def test_forms(gap, level, base):
    race, s = field(gap)
    p = build_plan(race, s, None)
    assert (p.confidence, p.points) == (level, base)
    q = build_plan(race, s, None, second_hole=True)
    assert q.points == base + 6 and q.amount <= 2900 and len(set(q.tickets)) == q.points


def test_popularity_never_changes_scores():
    race, s = field(7)
    before = [x.model_dump_json() for x in s]
    m = marks(s)
    p = build_plan(race, s, {u: 13 - u for u in range(1, 13)})
    assert before == [x.model_dump_json() for x in s] and m == marks(s)
    assert p.confidence == "高" and p.warnings  # 自信度は下げない
    assert [g["first"] for g in p.groups if g["label"] == "人気押さえ枠"] == [[12], [11]]
    assert all(g["points"] == 4 for g in p.groups if g["label"] == "人気押さえ枠")


def test_star_rules():
    _, s = field(3)
    stars, thin, _ = pick_stars(s, {1: 6, 4: 9, 5: 12, 6: 10, 9: 14, 10: 15})
    assert [x.umaban for x in stars] == [5, 4] or next(x.umaban for x in stars) == 5
    assert thin == [1] and len(stars) == 2


def test_cancel_removes_tickets():
    race, s = field(3)
    p = build_plan(race, s, None, cancelled={3})
    assert all(3 not in t for t in p.tickets)


def test_debut_and_jump_are_bought_like_other_races():
    """新馬戦と障害も買う（Ver.1.7。利用者の決定。Ver.1.6までは見送りだった）。"""
    for change in ({"class_name": "新馬"}, {"surface": "障害"}):
        race, s = field(3)
        usual = build_plan(race, s, None)
        p = build_plan(race.model_copy(update=change), s, None)
        assert not p.skip and p.skip_reason == "" and p.tickets == usual.tickets and p.tickets


def test_race_model_has_no_popularity():
    import json

    from app.domain import Race

    t = json.dumps(Race.model_json_schema(), ensure_ascii=False).lower()
    assert not any(w in t for w in ("popular", "odds", "人気", "オッズ"))


def test_limit():
    race, s = field(3)
    p = build_plan(race, s, {12: 1, 11: 2}, second_hole=True)
    assert p.amount <= 2900 and sum(g["label"] == "人気押さえ枠" for g in p.groups) == 1
    assert all(g[k] == sorted(g[k]) for g in p.groups for k in ("first", "second", "third"))
