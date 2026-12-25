"""利用者の指示でプロンプトを直す対話（ADR 0019）。判断は services/prompt_edits.py に置く。"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from app.api.deps import Db, Provider
from app.llm import catalog
from app.llm.edit import MAX_TEXT
from app.services import ai_queue, prompt_edits

router = APIRouter(prefix="/api/prompt-edits")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]


class EditIn(BaseModel):
    target: Literal["予想", "レース選び", "動画"]
    prompt_id: int | None = None  # 土台にする版。None なら今使っている版
    text: Text
    provider: Provider = "claude"
    model: str | None = None  # None ならそのAIの既定


class ReplyIn(BaseModel):
    text: Text


def _check(provider: str) -> None:
    if reason := ai_queue.problem(provider):
        raise HTTPException(409, reason)


@router.get("")
def latest(session: Db):
    return prompt_edits.latest(session)


@router.post("")
def create(body: EditIn, session: Db):
    """指示をAIに渡す。疑問があれば質問が返り、なければマイナーバージョンの下書きができる。"""
    try:
        model = catalog.check(body.provider, body.model)
    except catalog.UnknownModel as error:
        raise HTTPException(422, str(error)) from error
    _check(body.provider)
    try:
        job = prompt_edits.start(session, body.target, body.prompt_id, body.text, body.provider, model)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except prompt_edits.NotReady as error:
        raise HTTPException(409, str(error)) from error
    return {"job": job.id}


@router.post("/{job_id}/reply")
def reply(job_id: int, body: ReplyIn, session: Db):
    """AIの質問に答えて、続ける。"""
    try:
        _check(prompt_edits.provider_of(session, job_id))
        return {"job": prompt_edits.reply(session, job_id, body.text).id}
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except prompt_edits.NotReady as error:
        raise HTTPException(409, str(error)) from error
