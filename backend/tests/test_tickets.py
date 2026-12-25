import pytest
from app.scoring.daybets import STYLES, TYPES, points
from app.scoring.highpay import race_bets
from app.scoring.tickets import _expand, tickets
from test_daybets import lines
from test_highpay import OPEN, scored


def line(t, combos, label="x"):
    return {"type": t, "label": label, "combos": combos}


def bought(ts):
    """まとめた形から、実際に買う組を作り直す。"""
    out = []
    for t in ts:
        if len(t.columns) == 1 and t.type in ("単勝", "複勝"):
            out += [(t.type, (u,)) for u in t.columns[0]]
        elif len(set(map(tuple, t.columns))) == 1 and len(t.columns[0]) == 1:
            out.append((t.type, tuple(c[0] for c in t.columns)))  # 枠連のゾロ目
        else:
            out += [(t.type, c) for c in _expand(t.type, [set(c) for c in t.columns])]
    return out


@pytest.mark.parametrize("style", list(STYLES))
@pytest.mark.parametrize("cancelled", [frozenset(), frozenset({3})])
def test_same_combos_as_before(style, cancelled):
    """まとめても、買う組は足しも減らしもしない。点数も同じ"""
    ls, why = lines(style, [t for t in TYPES if t != "WIN5"], cancelled=cancelled)
    assert not why
    raw = [x.model_dump() for x in ls]
    ts = tickets(raw)
    want = {(x["type"], tuple(c)) for x in raw for c in x["combos"]}
    got = bought(ts)
    assert len(got) == len(set(got)), "同じ組を2回買っている"
    assert set(got) == want
    assert sum(t.points for t in ts) == points(ls)
    assert not any(set(cancelled) & set(u for c in t.columns for u in c) for t in ts if t.type != "枠連")


def test_fewer_tickets_than_combos():
    ls, _ = lines("大穴狙い", ["馬連", "3連複"])
    assert len(tickets([x.model_dump() for x in ls])) < points(ls)


def test_high_payout_combos_are_kept_as_they_are():
    """10万円以上狙いの3連単（ADR 0029）も、まとめて買う組が変わらない。"""
    raw = [x.model_dump() for x in race_bets(scored(16), OPEN, set()).lines]
    got = bought(tickets(raw))
    assert len(got) == 16 and set(got) == {("3連単", tuple(c)) for c in raw[0]["combos"]}


# 形の名前と書き方は、JRAのマークカード（通常・ボックス・ながし・フォーメーション）に合わせる。
# 2026-12-10 に「流し」「1着 1 固定 → 相手」から、マークカードの書き方へ変えた（表示だけの変更。買う組は同じ）


def test_nagashi_two_horses():
    t = tickets([line("馬連", [[1, 5], [2, 5], [5, 7]])])
    assert [(x.form, x.label, x.points) for x in t] == [("ながし", "軸 5 ／ 相手 1,2,7", 3)]


def test_box():
    t = tickets([line("3連複", [[1, 2, 3], [1, 2, 4], [1, 3, 4], [2, 3, 4]])])
    assert [(x.form, x.label, x.points) for x in t] == [("ボックス", "1,2,3,4", 4)]


def test_trio_one_axis():
    combos = [[1, a, b] for a, b in [(2, 3), (2, 4), (2, 5), (3, 4), (3, 5), (4, 5)]]
    t = tickets([line("3連複", combos)])
    assert [(x.form, x.label, x.points) for x in t] == [("軸1頭ながし", "軸 1 ／ 相手 2,3,4,5", 6)]


def test_exacta_first_fixed_and_multi():
    t = tickets([line("馬単", [[1, 2], [1, 3]]), line("馬単", [[4, 1], [1, 4]], "穴")])
    assert [(x.form, x.label, x.points) for x in t] == [("1着ながし", "軸 1 ／ 相手 2,3,4", 3), ("通常", "4→1", 1)]


def test_trifecta_formation():
    combos = [[1, b, c] for b in (2, 3) for c in (2, 3, 4) if b != c]
    t = tickets([line("3連単", combos)])
    assert [(x.form, x.label, x.columns, x.points) for x in t] == [
        ("フォーメーション", "1着 1 ／ 2着 2,3 ／ 3着 2,3,4", [[1], [2, 3], [2, 3, 4]], 4)
    ]


def test_single_and_win():
    t = tickets([line("単勝", [[3]]), line("単勝", [[9]], "穴馬"), line("複勝", [[3]])])
    assert [(x.type, x.form, x.label, x.points) for x in t] == [("単勝", "通常", "3,9", 2), ("複勝", "通常", "3", 1)]


def test_bracket_same_frame_is_plain():
    t = tickets([line("枠連", [[3, 3], [3, 5]])])
    assert sorted((x.form, x.label) for x in t) == [("通常", "3-3"), ("通常", "3-5")]


def test_trifecta_second_place_nagashi():
    t = tickets([line("3連単", [[a, 5, b] for a in (1, 2, 3) for b in (1, 2, 3) if a != b])])
    assert [(x.form, x.label, x.columns, x.points) for x in t] == [
        ("2着ながし", "軸 5 ／ 相手 1,2,3", [[1, 2, 3], [5], [1, 2, 3]], 6)
    ]


def test_trifecta_two_axes_nagashi():
    t = tickets([line("3連単", [[1, 2, c] for c in (3, 4, 5)])])
    assert [(x.form, x.label, x.points) for x in t] == [("1・2着ながし", "1着 1 ／ 2着 2 ／ 相手 3,4,5", 3)]


def test_trio_two_axes():
    t = tickets([line("3連複", [[1, 2, c] for c in (3, 4, 5)])])
    assert [(x.form, x.label, x.points) for x in t] == [("軸2頭ながし", "軸 1,2 ／ 相手 3,4,5", 3)]


def test_unordered_formation_columns():
    t = tickets([line("ワイド", [[1, 2], [1, 3], [2, 4], [3, 4]])])
    assert [(x.form, x.label, x.points) for x in t] == [("フォーメーション", "1頭目 1,4 ／ 2頭目 2,3", 4)]


def test_the_remembered_answer_cannot_be_changed_from_outside():
    given = [{"type": "3連単", "combos": [[1, 2, 3], [1, 3, 2]]}]
    first = tickets(given)
    before = [t.model_dump() for t in first]
    first[0].columns[0].append(9)
    assert [t.model_dump() for t in tickets(given)] == before
