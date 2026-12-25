import pytest
from app.collector import parse as P
from app.scoring import daybets
from app.scoring.daybets import (
    NO_HOLE,
    NO_POPULARITY,
    STYLES,
    TYPES,
    base_only_reason,
    holes,
    points,
    race_lines,
    settle_lines,
    win5_picks,
)
from app.scoring.engine import score_race
from helpers import mk_j, mk_race, mk_runner


def field(n=12, **k):
    race = mk_race([mk_runner(i) for i in range(1, n + 1)], **k)
    return race, score_race(race, [mk_j(i, 38 - 2 * i) for i in range(1, n + 1)])


POP = {1: 1, 2: 5, 3: 2, 4: 8, 5: 11, 6: 3, 7: 4, 8: 6, 9: 7, 10: 9, 11: 10, 12: 12}


def lines(style, types, pop=POP, cancelled=frozenset(), n=12, **k):
    race, s = field(n, **k)
    return race_lines(race, s, {u: p for u, p in pop.items() if u <= n}, set(cancelled), style, types)


@pytest.mark.parametrize(
    "t,n", [("単勝", 1), ("複勝", 1), ("ワイド", 2), ("枠連", 2), ("馬連", 3), ("馬単", 3), ("3連複", 6)]
)
def test_base_points(t, n):
    """人気の発表前は、基本形だけ"""
    ls, why = lines("大穴狙い", [t], pop={})
    assert not why and points(ls) == n


def test_holes():
    _, s = field()
    assert holes(s, POP, set(), "大穴狙い") == [5]


def test_only_longshot_style():
    """1日の予想は大穴狙いだけ。前の予想に残る方針の名前は、大穴狙いとして計算する"""
    assert list(STYLES) == ["大穴狙い"]
    _, s = field()
    for old in ("手堅く", "小穴狙い", "中穴狙い"):
        assert holes(s, POP, set(), old) == [5]
        assert lines(old, TYPES[:-1]) == lines("大穴狙い", TYPES[:-1])


# 3連単は highpay.py で作る（ADR 0029）
OTHERS = [t for t in TYPES if t not in ("3連単", "WIN5")]


def combos(ls):
    return [(x.type, tuple(c)) for x in ls for c in x.combos]


def base_lines(monkeypatch, types, pop=POP):
    """同じ人気で、穴馬を足さない基本形"""
    with monkeypatch.context() as m:
        m.setattr(daybets, "holes", lambda *a: [])
        return lines("大穴狙い", types, pop=pop)[0]


def test_hole_bets_are_base_plus_hole_and_no_duplicates(monkeypatch):
    """Ver.1.6：穴狙いは、基本形に、穴馬の買い目を足す。"""
    for t in OTHERS:
        base = base_lines(monkeypatch, [t])
        ls, why = lines("大穴狙い", [t])
        assert not why, t
        cs = combos(ls)
        assert len(cs) == len(set(cs)), t
        assert set(combos(base)) <= set(cs), t
        if t != "枠連":
            assert any(5 in c for _, c in cs), t


def test_hole_style_buys_base_when_no_hole(monkeypatch):
    """Ver.1.6：人気がない・方針に合う穴馬がいないときは、見送らずに基本形だけを買う（Ver.1.5は見送りだった）。"""
    for pop in ({}, {u: u for u in range(1, 10)}):
        base = base_lines(monkeypatch, OTHERS, pop=pop)
        ls, why = lines("大穴狙い", OTHERS, pop=pop)
        assert not why and combos(ls) == combos(base)
    _, s = field()
    assert base_only_reason(s, {}, set(), "大穴狙い") == NO_POPULARITY
    assert base_only_reason(s, {u: u for u in range(1, 10)}, set(), "大穴狙い") == NO_HOLE
    assert base_only_reason(s, POP, set(), "大穴狙い") == ""


def test_skips():
    assert lines("大穴狙い", ["単勝"], cancelled={1})[1] == "◎が取消"
    assert lines("大穴狙い", ["枠連"], n=8)[1] == "買える券種がない"


def test_cancelled_never_bought():
    for style in STYLES:
        ls, _ = lines(style, [t for t in TYPES if t != "枠連"], cancelled={3, 5})
        assert not any({3, 5} & set(c) for x in ls for c in x.combos)


def test_odds_page(html):
    odds, cancelled = P.parse_odds(html("odds"))
    assert len(odds) == 5 and odds[4] == 3.6 and cancelled == [6]
    assert P.popularity(odds) == {4: 1, 1: 2, 5: 3, 2: 4, 3: 5}
    assert P.parse_odds(html("odds_none")) == ({}, [])


def test_body_weights_on_the_odds_page(html):
    """当日の馬体重 {馬番: [体重, 増減]}。発表前の空欄は入れない（推測で埋めない）。"""
    # 「計不」は量れなかった印。発表前と分けるため [None, None] で残す
    assert P.parse_body_weights(html("odds")) == {1: [524, 4], 2: [480, 0], 4: [None, None], 5: [500, -12]}
    # 馬体重の欄そのものがないページ（作りが変わったときなど）は、発表前と言えないので None
    assert P.parse_body_weights(html("odds_none")) is None
    no_column = (
        '<div id="odds_list"><table class="tanpuku"><tbody><tr><td class="num">1</td></tr></tbody></table></div>'
    )
    assert P.parse_body_weights(no_column) is None
    # 初出走などで増減の数字がなければ None
    page = '<div id="odds_list"><table class="tanpuku"><tbody>'
    page += '<tr><td class="num">7</td><td class="h_weight">456</td></tr>'
    page += '<tr><td class="num">8</td><td class="h_weight">462(初出走)</td></tr>'
    assert P.parse_body_weights(page + "</tbody></table></div>") == {7: [456, None], 8: [462, None]}


def test_race_of():
    assert P.race_of("pw151ou1008202605021120261108Z/20") == ("京都", 11, "2026-11-08")
    assert P.race_of("pw01sde1008202605021120261108/DE") == ("京都", 11, "2026-11-08")
    assert P.race_of("pw01dde0107202604021120261206/C9") == ("中京", 11, "2026-12-06")
    assert P.meeting_date("pw15orl10082026050220261108/6F") == "2026-11-08"


def test_payouts_and_settle(html):
    h = html("result")
    pay = P.parse_payouts(h)
    assert pay["単勝"] == {"11": 450} and pay["複勝"]["3"] == 1840 and pay["枠連"] == {"4-6": 1330}
    assert pay["ワイド"]["3-8"] == 10710 and pay["馬単"] == {"11-8": 3440} and pay["3連単"] == {"11-8-3": 271010}
    assert P.parse_top3(h) == ([11, 8, 3], [5])
    ls = [
        dict(type="単勝", combos=[[11], [4]]),
        dict(type="馬連", combos=[[8, 11]]),
        dict(type="馬単", combos=[[8, 11]]),
        dict(type="3連単", combos=[[11, 8, 3]]),
    ]
    r = settle_lines(ls, pay, set(), {}, 200)
    assert r == {"stake": 1000, "refund": 0, "payout": 900 + 3340 + 542020, "profit": 545260, "hit": True, "hits": 3}


def test_refunds():
    w = {1: 1, 2: 1, 3: 2, 4: 3}
    ls = [dict(type="単勝", combos=[[3]]), dict(type="枠連", combos=[[1, 1], [1, 2], [1, 3]])]
    assert settle_lines(ls, {}, {3}, w, 100)["refund"] == 200  # 単勝3 と 枠1-2
    assert settle_lines(ls[1:], {}, {2}, w, 100)["refund"] == 100  # 1-1 は成立しない


def test_win5(html):
    d = P.parse_win5(html("win5"))
    assert d["legs"] == [["阪神", 10], ["中山", 10], ["中京", 11], ["阪神", 11], ["中山", 11]]
    assert d["winners"] == [[15], [12], [6], [10], [8]] and d["payout"] == 3271750
    b = P.parse_win5(html("win5_before"))
    assert b["legs"][0] == ["阪神", 10] and b["winners"] is None and b["payout"] is None
    _, s = field()
    g = dict(scored=s, pop=POP, cancelled=set(), confidence="低")
    assert win5_picks([{**g, "confidence": "高"}, g], "大穴狙い") == [[1], [1, 5]]
    assert win5_picks([g], "大穴狙い") == [[1, 5]]
    assert win5_picks([{**g, "cancelled": {1}, "pop": {}}], "大穴狙い") == [[2, 3]]
    assert win5_picks([{**g, "pop": {}}], "大穴狙い") == [[1, 2]]  # 人気がなければ◎○
