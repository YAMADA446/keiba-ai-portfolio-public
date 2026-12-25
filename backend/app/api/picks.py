"""荒れるレースを選ぶ（ADR 0008）。判断は services/picks.py に置く。"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import Db, Provider
from app.services import ai_queue, picks

router = APIRouter(prefix="/api/picks")
DATE = r"^\d{4}-\d{2}-\d{2}$"


class PickIn(BaseModel):
    date: str = Field(pattern=DATE)
    provider: Provider = "claude"


class ChooseIn(BaseModel):
    role: Literal["本命", "挑戦"]
    id: int | None


@router.get("/prompt")
def current_prompt(session: Db):
    """今の選び方の版（本命）と、試す版（挑戦）。使えなければ、その理由を返す。"""
    try:
        prompt = picks.current_prompt(session)
    except picks.NotReady as error:
        return {
            "id": None,
            "name": None,
            "hash": None,
            "problem": str(error),
            "challenger": None,
            "challenger_problem": "",
        }
    try:
        other = picks.challenger_prompt(session)
        challenger, problem = ({"id": other.id, "name": other.name, "hash": other.hash} if other else None), ""
    except picks.NotReady as error:
        challenger, problem = None, str(error)
    return {
        "id": prompt.id,
        "name": prompt.name,
        "hash": prompt.hash,
        "problem": "",
        "challenger": challenger,
        "challenger_problem": problem,
    }


@router.put("/prompt")
def choose_prompt(body: ChooseIn, session: Db):
    """本命（今の版）か挑戦（試す版）にするDBの版を決める。id が None なら外す。"""
    try:
        picks.choose(session, body.role, body.id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}


@router.post("")
def pick(body: PickIn, session: Db):
    """AIに、その日の荒れるレースを選ばせる。採点とオッズの取得が済んだレースだけを材料にする。"""
    if reason := ai_queue.problem(body.provider):
        raise HTTPException(409, reason)
    try:
        payloads = picks.payloads(session, body.date, body.provider)
    except picks.NotReady as error:
        raise HTTPException(409, str(error)) from error
    ids = [ai_queue.enqueue(session, "pick", payload).id for payload in payloads]
    return {"job": ids[0], "jobs": ids}


@router.get("")
def list_picks(session: Db, date: Annotated[str, Query(pattern=DATE)]):
    return picks.listing(session, date)


@router.get("/compare")
def pick_compare(session: Db):
    """同じ日に使った2つの版を、同じレースで比べる（ADR 0010）。"""
    return {"target": picks.TARGET, "pairs": picks.compare(session)}


@router.get("/stats")
def pick_stats(session: Db):
    return {"target": picks.TARGET, "versions": picks.stats(session)}
