"""3連単の買い目の形を、同じレースで比べる。DB・通信・AIを使わない純粋な関数だけを置く。

比べる案は記録だけで、買い目には使わない。2026-12-12 に、それまでに保存したレースを見て案を1つに決めた。
そのレースで案が良く見えるのは当たり前なので、決めた後のレース（SINCE から）と分けて数える。
"""

from dataclasses import dataclass

from app.review.settle import Outcome, settle, totals
from app.scoring.bets import Ticket, honmei_first
from app.scoring.engine import Scored

SINCE = "2026-12-13"
CURRENT, TRIAL = "今の基本形", "◎1着固定 → 2〜5位"


@dataclass(frozen=True)
class Entry:
    date: str
    current: list[Ticket]  # 保存した買い目
    trial: list[Ticket]
    outcome: Outcome


def entry(date: str, scored: list[Scored], plan: dict, cancelled: set[int], outcome: Outcome) -> Entry | None:
    """見送ったレースは、どちらの形でも数えない。"""
    if plan["skip"]:
        return None
    return Entry(date, [tuple(t) for t in plan["tickets"]], honmei_first(scored, cancelled), outcome)


def _summary(name: str, tickets: list[list[Ticket]], entries: list[Entry]) -> dict:
    rows = [settle(t, e.outcome) for t, e in zip(tickets, entries, strict=True)]
    t = totals(rows)
    rest = t["payout"] + t["refund"] - max((r["payout"] for r in rows), default=0)
    return {
        "name": name,
        "points": round(sum(map(len, tickets)) / len(rows), 1) if rows else None,
        **t,
        # 1本の大きな配当だけで良く見えていないかを確かめる
        "roi_without_best": round(rest / t["stake"] * 100, 1) if t["stake"] else None,
    }


def compare(entries: list[Entry]) -> dict:
    def period(xs: list[Entry]) -> list[dict]:
        return [_summary(CURRENT, [x.current for x in xs], xs), _summary(TRIAL, [x.trial for x in xs], xs)]

    return {
        "since": SINCE,
        "after": period([x for x in entries if x.date >= SINCE]),
        "before": period([x for x in entries if x.date < SINCE]),
    }
