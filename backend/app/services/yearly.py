"""1年の収支（ADR 0026）。確定した買い目を、1月1日に0円から数え直して足す。動画の「◯年の収支」と、答え合わせの画面に使う。

実際に買った金額（答え合わせの「実際に買った分」）は使わない。動画に出さないと決めてある（ADR 0017）。
"""

from itertools import groupby

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DayPlan
from app.services import day_plans

START = 2027  # この年から数える。前の年の動画には、年の収支を出さない


def _counted(session: Session, first: str, last: str) -> list[DayPlan]:
    """開催日ごとに、最後に確定した予想を1つずつ。確定の時刻がない古い記録は、いちばん前とみなす。"""
    found: dict[str, DayPlan] = {}
    plans = session.scalars(select(DayPlan).where(DayPlan.date >= first, DayPlan.date <= last))
    for plan in sorted((p for p in plans if p.locked), key=lambda p: (p.locked.get("locked_at") or "", p.id)):
        found[plan.date] = plan
    return [found[date] for date in sorted(found)]


def _total(session: Session, plans: list[DayPlan]) -> dict | None:
    """1年分の合計。plans は古い順。結果の出た買い目がまだなければ None。"""
    total = dict(stake=0, refund=0, payout=0)
    days, waiting, until = 0, 0, ""
    for plan in plans:
        settled = day_plans.settlement(session, plan)
        waiting += settled["waiting"]
        if not settled["total"]["stake"]:  # 結果待ちか、見送りだけの日
            continue
        days, until = days + 1, plan.date
        for key in total:
            total[key] += settled["total"][key]
    if not days:
        return None
    return dict(year=int(until[:4]), until=until, days=days, **day_plans.with_profit(total), waiting=waiting)


def balance(session: Session, plan: DayPlan, with_day: bool) -> dict | None:
    """この予想の開催日までの、その年の収支。with_day が偽なら、この日を除く（予想だけの動画）。

    2027年より前か、結果の出た買い目がまだなければ None。other は、この日を別の予想で数えているか。
    """
    year = int(plan.date[:4])
    if year < START:
        return None
    counted = _counted(session, f"{year}-01-01", plan.date)
    if not with_day:
        counted = [p for p in counted if p.date != plan.date]
    total = _total(session, counted)
    return total and {**total, "other": any(p.date == plan.date and p.id != plan.id for p in counted)}


def years(session: Session) -> dict:
    """年ごとの収支を、新しい年から。答え合わせの画面に出す。数え方は動画と同じ。"""
    plans = _counted(session, f"{START}-01-01", "9999-12-31")
    by_year = [list(group) for _, group in groupby(plans, key=lambda p: p.date[:4])]
    return {"start": START, "years": [x for group in reversed(by_year) if (x := _total(session, group))]}
