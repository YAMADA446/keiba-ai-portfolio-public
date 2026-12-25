"""3連単10万円以上を狙う買い目（ADR 0029）。オッズも馬も架空。"""

import ast
from pathlib import Path

import pytest
from app.scoring import highpay
from app.scoring.engine import score_race
from app.scoring.highpay import FLOOR, LOW_CHANCE, MIN_CHANCE, NO_ODDS, POINTS, TARGET, chance, estimates, race_bets
from helpers import mk_j, mk_race, mk_runner

# 16頭で、1番人気が4倍台の割れたオッズ
OPEN = dict(enumerate([4.5, 5.0, 6.5, 8.0, 9.0, 12.0, 15.0, 18.0, 22.0, 28.0, 35.0, 45.0, 60.0, 80.0, 110.0, 150.0], 1))
# 架空のオッズ。9頭で、2頭だけが売れている（10万円を超える組はあるが、見込みは低い）
SOLID = dict(enumerate([2.2, 2.8, 9.0, 11.0, 14.0, 18.0, 20.0, 25.0, 35.0], 1))


def scored(n):
    race = mk_race([mk_runner(i) for i in range(1, n + 1)])
    return score_race(race, [mk_j(i, 38 - 2 * i) for i in range(1, n + 1)])


def combos(bets):
    return [tuple(c) for line in bets.lines for c in line.combos]


def test_estimates_cover_every_order_and_sum_to_the_payback():
    found = estimates(SOLID)
    assert len(found) == 9 * 8 * 7 and all(len(set(c)) == 3 for c in found)
    assert sum(highpay.PAYBACK / yen for yen in found.values()) == pytest.approx(1)
    assert found[(1, 2, 3)] < found[(3, 2, 1)] < found[(9, 8, 7)]


def test_chance_is_higher_in_an_open_race():
    assert 0 < chance(SOLID) < MIN_CHANCE < chance(OPEN) < 1
    assert chance({}) == 0 and chance({1: 2.0, 2: 3.0}) == 0


def test_buys_only_combos_expected_to_pay_over_the_floor():
    bets = race_bets(scored(16), OPEN, set())
    found = estimates(OPEN)
    got = combos(bets)
    assert bets.skip_reason == "" and len(got) == len(set(got)) == POINTS
    assert TARGET < FLOOR <= min(found[c] for c in got)
    # 評価8位以内の馬だけ。その中で、いちばん当たりやすい（予想配当の低い）組から選ぶ
    assert {u for c in got for u in c} <= set(range(1, 9))
    rest = [y for c, y in found.items() if max(c) <= 8 and y >= FLOOR and c not in got]
    assert max(found[c] for c in got) <= min(rest)


def test_horse_ranked_ninth_is_not_bought():
    """評価8位までを使う。境目の両側を確かめる。"""
    odds = {u: 10.0 for u in range(1, 17)}
    used = {u for c in combos(race_bets(scored(16), {**odds, 8: 9.0, 9: 9.0}, set())) for u in c}
    assert 8 in used and 9 not in used


def test_solid_race_is_not_bought():
    """頭数が少なく、1番人気が抜けた堅いレースは買わない。"""
    bets = race_bets(scored(9), SOLID, set())
    assert bets.skip_reason == LOW_CHANCE and bets.lines == [] and bets.chance == chance(SOLID)


def test_chance_boundary(monkeypatch):
    for value, reason in ((MIN_CHANCE, ""), (MIN_CHANCE - 0.001, LOW_CHANCE)):
        monkeypatch.setattr(highpay, "chance", lambda odds, v=value: v)
        assert race_bets(scored(16), OPEN, set()).skip_reason == reason


def test_nothing_before_odds():
    bets = race_bets(scored(16), {}, set())
    assert bets.skip_reason == NO_ODDS and bets.lines == [] and bets.chance is None


def test_cancelled_horse_is_removed_from_odds_and_bets():
    bets = race_bets(scored(16), OPEN, {3})
    assert combos(bets) and not any(3 in c for c in combos(bets))
    assert bets.chance == chance({u: o for u, o in OPEN.items() if u != 3})


def test_scores_never_change():
    s = scored(16)
    before = [x.model_dump_json() for x in s]
    race_bets(s, OPEN, set())
    assert before == [x.model_dump_json() for x in s]


def test_budget_keeps_the_most_open_races():
    """予算は、10万円以上の見込みの高いレースから使う。買い目は削らず、レースごと見送る。"""
    b = dict(amount=1600, skip=False, skip_reason="")
    items = [
        {**b, "key": "a", "chance": 0.35},
        {**b, "key": "b", "chance": 0.5},
        {**b, "key": "c", "chance": 0.4},
        {**b, "key": "d", "chance": 0.9, "skip": True, "skip_reason": "発走済み"},
        {**b, "key": "e", "chance": 0.4},
    ]

    def kept(budget):
        return [i["key"] for i in highpay.apply_budget(items, budget) if not i["skip"]]

    assert kept(6400) == ["a", "b", "c", "e"] and kept(6399) == ["b", "c", "e"]
    assert kept(3200) == ["b", "c"] and kept(1600) == ["b"] and kept(1599) == []
    got = highpay.apply_budget(items, 1600)
    assert [i["skip_reason"] for i in got] == [
        "予算を超えるため見送り",
        "",
        *["予算を超えるため見送り"],
        "発走済み",
        "予算を超えるため見送り",
    ]
    assert all(i["amount"] == 1600 for i in got) and not items[0]["skip"]  # 渡した一覧は変えない


@pytest.mark.parametrize("name", ["engine", "formula"])
def test_scoring_never_reads_the_payout_estimates(name):
    """採点の計算は、オッズを使う計算（highpay）も、買い目の計算も読み込まない（ADR 0002）。"""
    tree = ast.parse((Path(highpay.__file__).parent / f"{name}.py").read_text("utf-8"))
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names}
    assert not any(word in x for x in names for word in ("highpay", "bets"))
