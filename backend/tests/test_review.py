from app.models import ResultRow
from app.review.settle import Outcome, accuracy, settle, totals
from app.services.reviews import outcome_of


def test_refund_is_not_a_loss():
    t = totals([{"stake": 20000, "refund": 500, "payout": 60000, "hit": True}])
    assert t["profit"] == 40500 and t["roi"] == 302.5


def test_hit_and_refund():
    o = Outcome(order=[15, 16, 2], trifecta_payout=50000, cancelled=[12])
    s = settle([(15, 16, 2), (15, 2, 16), (12, 1, 2)], o)
    assert s == {"stake": 300, "refund": 100, "payout": 50000, "profit": 49800, "hit": True}


def test_official_table_decides_the_hits():
    """レース後の失格で着順だけが繰り上がっても、払戻の表の組番を当たりにする。"""
    o = Outcome(order=[5, 6, 10], trifecta_payout=2720, trifecta={"3-5-6": 2720})
    s = settle([(3, 5, 6), (5, 6, 10)], o)
    assert (s["payout"], s["hit"]) == (2720, True)
    assert settle([(5, 6, 10)], o)["hit"] is False


def test_dead_heat_pays_every_winning_ticket():
    o = Outcome(order=[1, 2, 3], trifecta_payout=3000, trifecta={"1-2-3": 3000, "1-3-2": 4000})
    assert settle([(1, 2, 3), (1, 3, 2), (2, 1, 3)], o)["payout"] == 7000


def test_the_table_is_used_unless_the_payout_was_typed_by_hand():
    def outcome(yen, payouts):
        saved = {"order": [5, 6, 10], "trifecta_payout": yen, "cancelled": []}
        return outcome_of(ResultRow(outcome=saved, payouts=payouts))

    table = {"3連単": {"3-5-6": 2720}}
    assert outcome(2720, table).trifecta == {"3-5-6": 2720}
    assert outcome(9999, table).trifecta == {}  # 手で直した払戻は、入れた着順と払戻で計算する
    assert outcome(2720, None).trifecta == {}
    # 保存する形は変えない（表は payouts にある）
    assert "trifecta" not in outcome(2720, table).model_dump()


def test_accuracy():
    a = accuracy(
        [{"ranks": {1: 1, 2: 9, 3: 3, 4: 7}, "order": [1, 2, 3]}, {"ranks": {1: 1, 2: 2, 4: 7}, "order": [2, 4, 1]}]
    )
    assert a["honmei_win"] == 50 and a["honmei_place"] == 100 and a["second_unmarked"] == 50
    assert a["second_unmarked_without_note"] == 100
