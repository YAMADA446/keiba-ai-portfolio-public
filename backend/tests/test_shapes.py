"""買い目の形を、同じレースで比べる。"""

from app.review.settle import Outcome
from app.review.shapes import SINCE, Entry, compare, entry
from app.scoring.bets import build_plan, honmei_first
from app.scoring.engine import score_race
from helpers import mk_j, mk_race, mk_runner


def scored(n=8):
    race = mk_race([mk_runner(i) for i in range(1, n + 1)])
    return race, score_race(race, [mk_j(i, 40 - i * 4) for i in range(1, n + 1)])


def test_honmei_first():
    _, s = scored()
    tickets = honmei_first(s)
    assert len(tickets) == len(set(tickets)) == 12
    assert {t[0] for t in tickets} == {1} and {u for t in tickets for u in t[1:]} == {2, 3, 4, 5}
    # 取消の馬は外す。下の順位から繰り上げない（今の基本形と同じ）
    assert len(honmei_first(s, {3})) == 6 and honmei_first(s, {1}) == []


def test_skipped_race_is_not_counted_in_either_shape():
    race, s = scored()
    plan = build_plan(race, s, None).model_dump()
    outcome = Outcome(order=[1, 2, 3], trifecta_payout=1000)
    assert entry("2099-01-01", s, {**plan, "skip": True}, set(), outcome) is None
    got = entry("2099-01-01", s, plan, set(), outcome)
    assert got.current == plan["tickets"] and got.trial == honmei_first(s)


def test_compare_splits_races_by_when_the_trial_was_fixed():
    def e(date, payout, order=(1, 2, 3), cancelled=()):
        outcome = Outcome(order=list(order), trifecta_payout=payout, cancelled=list(cancelled))
        return Entry(date, [(1, 2, 3), (2, 1, 3)], [(1, 2, 3)], outcome)

    d = compare([e("2026-12-12", 9000), e(SINCE, 300), e("2026-12-20", 500, (2, 1, 3))])
    assert [x["races"] for x in d["before"] + d["after"]] == [1, 1, 2, 2]
    current, trial = d["after"]
    assert (current["points"], current["stake"], current["payout"], current["hits"]) == (2, 400, 800, 2)
    assert (current["roi"], current["roi_without_best"]) == (200, 75)
    assert (trial["stake"], trial["payout"], trial["hits"], trial["roi_without_best"]) == (200, 300, 1, 0)
    # 発走前に取り消した馬の分は、返還として数える
    refunded = compare([e(SINCE, 300, (1, 2, 4), (3,))])["after"][1]
    assert (refunded["refund"], refunded["roi"]) == (100, 100)
    empty = compare([])["after"][0]
    assert (empty["races"], empty["points"], empty["roi"], empty["roi_without_best"]) == (0, None, None, None)


def test_review_returns_the_shapes(env):
    d = env[0].get("/api/review").json()["shapes"]
    assert d["since"] == SINCE and [x["name"] for x in d["after"]] == ["今の基本形", "◎1着固定 → 2〜5位"]
