"""収支の推移。開催日ごとの収支と、その累計。答え合わせの画面のグラフに使う。"""

from collections.abc import Iterable

from sqlalchemy.orm import Session

from app.services import day_plans, reviews

MONEY = ("stake", "refund", "payout")


def cumulate(entries: Iterable[tuple[str, dict]]) -> list[dict]:
    """（開催日, 金額）を日ごとに足し、古い順に累計を付ける。何も買っていない日は入れない。

    waiting は、まだ結果のない買い目の数。残っている日の収支は、これから変わる。
    """
    days: dict[str, dict] = {}
    for date, money in entries:
        day = days.setdefault(date, dict.fromkeys((*MONEY, "waiting"), 0))
        for key in day:
            day[key] += money.get(key, 0)
    rows, total = [], 0
    for date, day in sorted(days.items()):
        if not day["stake"]:
            continue
        profit = day["payout"] + day["refund"] - day["stake"]
        total += profit
        rows.append({"date": date, **day, "profit": profit, "cumulative": total})
    return rows


def trend(session: Session) -> dict[str, list[dict]]:
    """全期間の推移。合計は、答え合わせの全期間の収支と同じになる。"""
    plans = day_plans.locked_results(session, None)["plans"]
    races = reviews.money_rows(session)
    return {
        "locked": cumulate((x["date"], {**x["total"], "waiting": x["waiting"]}) for x in plans),
        "actual": cumulate((x["date"], x["actual"]) for x in races),
        "proposed": cumulate((x["date"], x["proposed"]) for x in races if x["proposed"]),
    }
