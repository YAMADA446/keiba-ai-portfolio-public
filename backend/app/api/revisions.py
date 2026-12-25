"""答え合わせから、プロンプトを直す（ADR 0016）。判断は services/revisions.py に置く。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import Db, Provider
from app.llm import catalog
from app.services import ai_queue, revisions

router = APIRouter(prefix="/api/revisions")


class RevisionIn(BaseModel):
    target: Literal["予想", "レース選び"]
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")  # None なら全期間
    provider: Provider = "claude"
    model: str | None = None  # None ならそのAIの既定


@router.get("")
def latest(session: Db):
    return revisions.latest(session)


@router.post("")
def create(body: RevisionIn, session: Db):
    """AIに直す箇所を挙げさせる。できた版は下書きとして残り、勝手には使わない。"""
    try:
        model = catalog.check(body.provider, body.model)
    except catalog.UnknownModel as error:
        raise HTTPException(422, str(error)) from error
    if reason := ai_queue.problem(body.provider):
        raise HTTPException(409, reason)
    try:
        payload = revisions.payload(session, body.target, body.date, body.provider, model)
    except revisions.NotReady as error:
        raise HTTPException(409, str(error)) from error
    return {"job": ai_queue.enqueue(session, "revise", payload).id}
