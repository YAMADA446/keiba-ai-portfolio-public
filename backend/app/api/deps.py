import re
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session as DbSession

from app.models import Session
from app.services.race_search import Where

Provider = Literal["claude", "chatgpt", "gemini"]


def get_session():
    with Session.begin() as session:
        yield session


Db = Annotated[DbSession, Depends(get_session)]


def _where(
    year: Annotated[int | None, Query(ge=1900, le=2999)] = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
    date: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    venue: Annotated[str | None, Query(max_length=20)] = None,
    number: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> Where:
    return Where(year, month, date, venue, number)


SearchWhere = Annotated[Where, Depends(_where)]
PageNo = Annotated[int, Query(ge=1)]


def require(session: DbSession, model, key: int):
    row = session.get(model, key)
    if not row:
        raise HTTPException(404, "見つかりません")
    return row


def markdown_file(text: str, filename: str) -> PlainTextResponse:
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", filename)  # ファイル名に使えない文字
    return PlainTextResponse(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
