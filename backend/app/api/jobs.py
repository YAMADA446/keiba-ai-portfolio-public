from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.deps import Db, require
from app.models import Job
from app.services import ai_queue, prompt_edits
from app.status import ACTIVE, JobStatus

router = APIRouter(prefix="/api/jobs")
RECENT = timedelta(hours=24)  # メニューで知らせる、止まった仕事の範囲。古い失敗は知らせ続けない


def _row(job: Job) -> dict:
    return {
        "id": job.id,
        "kind": job.kind,
        # 資料の全文は大きいので、一覧には出さない
        "payload": {key: value for key, value in job.payload.items() if key not in ("snapshot", "materials")},
        "status": job.status,
        "progress": job.progress,
        "error": job.error,
        "created": job.created.isoformat(),
        "updated": (job.updated or job.created).isoformat(),
    }


@router.get("")
def list_jobs(session: Db):
    return [_row(job) for job in session.scalars(select(Job).order_by(Job.id.desc()).limit(60))]


@router.get("/page")
def page_jobs(
    session: Db,
    status: JobStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """画面の「処理の状況」用。状態で絞り、新しい順に1ページ分だけ返す。"""
    query = select(Job)
    if status:
        query = query.where(Job.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = session.scalars(query.order_by(Job.id.desc()).offset((page - 1) * size).limit(size))
    counts = dict(session.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    return {
        "items": [_row(job) for job in items],
        "total": total,
        "page": page,
        "size": size,
        "counts": {state.value: counts.get(state.value, 0) for state in JobStatus},
    }


@router.get("/summary")
def summarize_jobs(session: Db):
    """メニューに出す件数。動いている仕事と、最近止まった仕事（失敗・枠切れ）。"""

    def count(*where) -> int:
        return session.scalar(select(func.count()).select_from(Job).where(*where)) or 0

    stopped = Job.status.in_((JobStatus.FAILED, JobStatus.LIMITED))
    return {
        "active": count(Job.status.in_(ACTIVE)),
        "stopped": count(stopped, Job.updated >= datetime.now(UTC) - RECENT),
    }


@router.post("/{job_id}/retry")
def retry(job_id: int, session: Db):
    job = require(session, Job, job_id)
    if job.status not in (JobStatus.FAILED, JobStatus.LIMITED):
        raise HTTPException(409, "失敗した仕事だけやり直せます")
    if job.kind in ai_queue.BRIDGE_KINDS and ai_queue.provider_of(job) in ai_queue.bridge.disconnected:
        raise HTTPException(409, ai_queue.DISCONNECTED)
    if job.kind == "edit":
        try:
            prompt_edits.check_retry(session, job)
        except prompt_edits.NotReady as error:
            raise HTTPException(409, str(error)) from error
    # やり直しで追加請求になることはない
    job.payload = {k: v for k, v in job.payload.items() if k not in ("paid", "was_paid", "snapshot")}
    job.status, job.error, job.progress = JobStatus.WAITING, "", ""
    return {"ok": True}
