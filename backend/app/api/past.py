"""過去のレース結果の収集と検索（ADR 0007）。判断は services/past.py に置く。"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import Db, PageNo, SearchWhere
from app.services import past

router = APIRouter(prefix="/api/past")
MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class PastIn(BaseModel):
    start: str = Field(pattern=MONTH)
    end: str = Field(pattern=MONTH)
    odds: bool = False  # 最終の単勝オッズも読む（ページ数がおよそ2倍）
    details: bool = False  # 前に集めたレースに、馬名・タイムなどを足す（結果のページを読み直す）


@router.post("")
def queue(body: PastIn, session: Db):
    if body.start > body.end:
        raise HTTPException(422, "始めの月が、終わりの月より後になっています")
    if body.end >= past.this_month():
        raise HTTPException(422, "終わっていない月は集められません（先月までにしてください）")
    if body.start < past.FIRST:
        raise HTTPException(422, f"{past.FIRST}より前の結果は検索できません")
    months = past.months_between(body.start, body.end)
    if len(months) > past.MAX_MONTHS:
        raise HTTPException(422, f"1回に頼めるのは{past.MAX_MONTHS}か月までです")
    return {"queued": past.queue(session, months, body.odds, body.details)}


@router.get("")
def summary(session: Db):
    return past.summary(session)


@router.get("/results")
def search_results(
    session: Db, where: SearchWhere, payout: Annotated[int | None, Query(ge=1, lt=10**9)] = None, page: PageNo = 1
):
    """payout は、3連単の払戻（100円あたり）の下限。"""
    return past.search_results(session, where, page, payout)


@router.get("/results/{key}")
def get_result(key: str, session: Db):
    if (detail := past.result_detail(session, key)) is None:
        raise HTTPException(404, "このレースの結果はありません")
    return detail
