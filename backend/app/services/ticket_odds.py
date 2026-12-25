"""確定した買い目のオッズ（ADR 0028）。

利用者が押したときだけ、買ったレースの3連単のページを読み、買った組の倍率だけを残す。
画面に出すだけで、採点・買い目・AIへの依頼には使わない。WIN5は、発売中に組ごとのオッズが出ないので対象外。
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.collector import parse as P
from app.models import DayPlan, Job, Session, TicketOdds
from app.services.jra_tasks import ODDS, TOP_ODDS
from app.status import ACTIVE

KIND = "ticket_odds"
TYPE = "3連単"


class CannotFetch(Exception):
    """オッズを取れない理由。"""


def _combos(item: dict) -> list[tuple[int, ...]]:
    return [tuple(combo) for line in item["lines"] if line["type"] == TYPE for combo in line["combos"]]


def _bought(plan: DayPlan) -> dict[tuple[str, int], dict]:
    """買ったレース {(競馬場, レース番号): 確定した買い目}"""
    items = (plan.locked or {}).get("items", [])
    return {(x["venue"], x["number"]): x for x in items if not x["skip"] and _combos(x)}


def _jobs(session: DbSession, plan_id: int) -> list[Job]:
    """この予想の仕事。新しい順。"""
    jobs = session.scalars(select(Job).where(Job.kind == KIND).order_by(Job.id.desc()))
    return [job for job in jobs if job.payload.get("plan_id") == plan_id]


def request(session: DbSession, plan: DayPlan) -> int:
    if not plan.locked:
        raise CannotFetch("買い目を確定してから取得してください")
    if not _bought(plan):
        raise CannotFetch("オッズを取れる買い目がありません（WIN5は、組ごとのオッズが発表されません）")
    for job in _jobs(session, plan.id):
        if job.status in ACTIVE:
            return job.id
    job = Job(kind=KIND, payload={"plan_id": plan.id, "date": plan.date})
    session.add(job)
    session.flush()
    return job.id


def fetch(client, plan_id: int, log) -> int:
    """買ったレースのオッズを読む。読めなかったレースは前の値を残し、最後にまとめて知らせる。"""
    with Session() as s:
        plan = s.get(DayPlan, plan_id)
        date, left = plan.date, _bought(plan)
    total = len(left)
    meets = [c for c in P.parse_links(client.get(ODDS, TOP_ODDS, 60), "pw15orl") if P.meeting_date(c) == date]
    if not meets:
        raise ValueError(f"{date} のオッズは、JRAの今の一覧にありません（発表前か、掲載が終わっています）")
    for m in meets:
        if not left:
            break
        for c in P.parse_links(client.get(ODDS, m, 60), "pw158ou"):
            where = P.race_of(c)
            if not where or where[2] != date or where[:2] not in left:
                continue
            log(f"{where[0]}{where[1]}Rの3連単のオッズを確認中")
            html = client.get(ODDS, c, 60)
            odds = P.parse_trifecta_odds(html)
            if not odds:
                continue
            item = left.pop(where[:2])
            with Session.begin() as s:
                s.merge(
                    TicketOdds(
                        plan_id=plan_id,
                        race_id=item["id"],
                        odds={"-".join(map(str, combo)): odds.get(combo) for combo in _combos(item)},
                        as_of=P.odds_time(html),
                        fetched=datetime.now(UTC),
                    )
                )
    if left:
        names = "、".join(f"{venue}{number}R" for venue, number in left)
        raise ValueError(f"オッズを読めなかったレースがあります：{names}（ほかの{total - len(left)}レースは取得済み）")
    return total


def show(session: DbSession, plan: DayPlan) -> dict | None:
    """画面に出す形。確定していなければ None。"""
    if not plan.locked:
        return None
    rows = session.scalars(select(TicketOdds).where(TicketOdds.plan_id == plan.id))
    job = next(iter(_jobs(session, plan.id)), None)
    return {
        "races": {row.race_id: {"odds": row.odds, "as_of": row.as_of, "fetched": row.fetched} for row in rows},
        "job": {"status": job.status, "progress": job.progress, "error": job.error} if job else None,
    }
