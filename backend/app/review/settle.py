"""答え合わせの計算。"""

from pydantic import Field

from app.domain import Strict


class Outcome(Strict):
    order: list[int]  # 1〜3着の馬番
    trifecta_payout: int  # 100円あたり
    cancelled: list[int] = Field(default_factory=list)
    # JRAの払戻の表の3連単 {"3-5-6": 2720}。結果の payouts から入れるので、ここには保存しない。
    # 空（手で入れた結果）なら、着順と trifecta_payout で計算する
    trifecta: dict[str, int] = Field(default_factory=dict, exclude=True)

    def winners(self) -> dict[str, int]:
        """当たりの組番と払戻。失格で繰り上がった着順や同着でも、払戻の表があればそのとおりにする。"""
        return self.trifecta or {"-".join(map(str, self.order)): self.trifecta_payout}


def settle(tickets: list[tuple[int, int, int]], outcome: Outcome, unit: int = 100) -> dict:
    bad = set(outcome.cancelled)
    refunded = [t for t in tickets if set(t) & bad]
    live = [t for t in tickets if not set(t) & bad]
    winners = outcome.winners()
    hits = [winners[key] for t in live if (key := "-".join(map(str, t))) in winners]
    stake, payout, refund = len(tickets) * unit, sum(hits) * unit // 100, len(refunded) * unit
    return {"stake": stake, "refund": refund, "payout": payout, "profit": payout + refund - stake, "hit": bool(hits)}


def totals(rows: list[dict]) -> dict:
    t = {k: sum(r[k] for r in rows) for k in ("stake", "refund", "payout")}
    t["profit"] = t["payout"] + t["refund"] - t["stake"]
    # 回収率：（払戻＋返還）÷投資
    t["roi"] = round((t["payout"] + t["refund"]) / t["stake"] * 100, 1) if t["stake"] else None
    t["hits"], t["races"] = sum(r["hit"] for r in rows), len(rows)
    return t


def accuracy(rows: list[dict]) -> dict:
    """rows: ranks={馬番:順位}, order=[1〜3着]。印は順位8位以内（注を含む）。"""
    n = len(rows)
    if not n:
        return {"races": 0}
    ranks = [[r["ranks"].get(u) for u in r["order"]] for r in rows]
    placed = [x for x in ranks for x in x]

    def out(x, limit):
        return x is None or x > limit

    return {
        "races": n,
        "honmei_win": round(sum(r[0] == 1 for r in ranks) / n * 100, 1),
        "honmei_place": round(sum(1 in r for r in ranks) / n * 100, 1),
        "unmarked": round(sum(out(x, 8) for x in placed) / len(placed) * 100, 1),
        "unmarked_without_note": round(sum(out(x, 6) for x in placed) / len(placed) * 100, 1),
        "second_unmarked": round(sum(out(r[1], 8) for r in ranks) / n * 100, 1),
        "second_unmarked_without_note": round(sum(out(r[1], 6) for r in ranks) / n * 100, 1),
        "winner_ranks": [r[0] for r in ranks],
    }
