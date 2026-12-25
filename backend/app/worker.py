"""jobs表の収集の仕事を1つずつ処理する。AIの仕事は bridge/ が受け取る。"""

import threading
import time
import traceback

from sqlalchemy import select, update

from app.collector import build
from app.collector.client import JraClient
from app.models import Job, Session
from app.services import day_plans, jra_tasks, past, ticket_odds, videos, youtube
from app.services.predictions import save_race
from app.status import JobStatus

KINDS = ("collect", "day", "going", "odds", "results", "ticket_odds", "past", "video", "youtube")
# 動画づくりと YouTube へのアップは、別の列で動かす。過去の結果の収集（1か月で数十分〜数時間）の後ろで待たせない
MEDIA_KINDS = ("video", "youtube")
MAIN_KINDS = tuple(k for k in KINDS if k not in MEDIA_KINDS)


def run(job_id: int, client: JraClient | None) -> None:
    with Session() as s:
        job = s.get(Job, job_id)
        kind, pl = job.kind, job.payload

    def log(t: str) -> None:
        with Session.begin() as s:
            s.execute(update(Job).where(Job.id == job_id).values(progress=t))

    if kind == "collect":
        race = build.collect_race(client, pl["cname"], log)
        with Session.begin() as s:
            save_race(s, race, pl["cname"])
    elif kind == "day":
        jra_tasks.collect_day(client, pl["date"], pl.get("refresh", False), log)
    elif kind == "going":
        jra_tasks.refresh_going(client, pl["date"], log)
    elif kind == "odds":
        jra_tasks.fetch_odds(client, pl["date"], log)
    elif kind == "results":
        jra_tasks.fetch_results(client, pl["date"], log)
    elif kind == "ticket_odds":
        ticket_odds.fetch(client, pl["plan_id"], log)
    elif kind == "past":
        past.collect_month(client, pl["month"], pl.get("odds", False), log, pl.get("details", False))
    elif kind == "video":
        videos.make(pl["video_id"], log)
    elif kind == "youtube":
        youtube.upload(pl["upload_id"], log)
    else:
        raise ValueError(kind)


def next_job(s, kinds: tuple[str, ...] = MAIN_KINDS):
    """次に行う仕事。過去の結果（1件で数十分かかる）は、ほかの仕事が待っていないときだけ行う。"""
    return s.scalar(
        select(Job)
        .where(Job.status == JobStatus.WAITING, Job.kind.in_(kinds))
        .order_by(Job.kind == "past", Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )


def conductor() -> None:
    """1日の予想を次の段階へ進める。収集中でも止まらないよう、別に動かす。"""
    while True:
        try:
            day_plans.advance()
        except Exception:
            traceback.print_exc()
        time.sleep(3)


def lane(kinds: tuple[str, ...], client: JraClient | None) -> None:
    """1つの列の仕事を、順に1つずつ行う。"""
    while True:
        with Session.begin() as s:
            job = next_job(s, kinds)
            jid = job.id if job else None
            if job:
                job.status = JobStatus.RUNNING
        if jid is None:
            time.sleep(2)
            continue
        try:
            run(jid, client)
            vals = dict(status=JobStatus.DONE, progress="完了", error="")
        except Exception as e:
            traceback.print_exc()
            vals = dict(
                status=JobStatus.FAILED,
                error=str(e)
                if isinstance(e, (ValueError, RuntimeError, videos.NotReady))
                else f"{type(e).__name__}: {e}",
            )
        with Session.begin() as s:
            s.execute(update(Job).where(Job.id == jid).values(**vals))


def main() -> None:
    with Session.begin() as s:  # 途中で止まった仕事を戻す
        s.execute(
            update(Job).where(Job.status == JobStatus.RUNNING, Job.kind.in_(KINDS)).values(status=JobStatus.WAITING)
        )
    threading.Thread(target=conductor, daemon=True).start()
    # 動画と YouTube は JRA に触れないので、収集の道具（client）を渡さない
    threading.Thread(target=lane, args=(MEDIA_KINDS, None), daemon=True).start()
    lane(MAIN_KINDS, JraClient())


if __name__ == "__main__":
    main()
