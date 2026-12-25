import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Db, PageNo, Provider, SearchWhere, markdown_file, require
from app.api.predictions import prediction_json
from app.collector import markdown_parser
from app.domain import Race
from app.llm import catalog
from app.models import RaceRow, ResultRow
from app.review.settle import Outcome
from app.services import ai_queue, predictions, race_search, reviews

router = APIRouter(prefix="/api/races")


class MarkdownIn(BaseModel):
    text: str = Field(max_length=1_000_000)


class GoingIn(BaseModel):
    going: str = Field(pattern="^(良|稍重|重|不良)$")


class ResultIn(BaseModel):
    outcome: Outcome
    actual_stake: int = Field(0, ge=0)
    actual_payout: int = Field(0, ge=0)
    actual_refund: int = Field(0, ge=0)
    note: str = ""


@router.get("")
def list_races(session: Db):
    rows = session.scalars(select(RaceRow).order_by(RaceRow.date.desc(), RaceRow.key))
    return [_summary(session, row) for row in rows]


def _summary(session: Db, row: RaceRow) -> dict:
    race, prediction = Race(**row.data), predictions.latest(session, row.id)
    return {
        "id": row.id,
        "key": row.key,
        "date": race.date,
        "venue": race.venue,
        "number": race.number,
        "name": race.name,
        "start_time": race.start_time,
        "runners": len(race.active),
        "course": f"{race.surface}{race.distance}m",
        "missing": max(0, row.markdown.count("未取得") - 1),  # 見出しの1つを除く
        "predicted": bool(prediction),
        "confidence": prediction.plan["confidence"] if prediction and prediction.plan else None,
        "has_result": bool(session.get(ResultRow, row.id)),
    }


# 「/{race_id}」より先に置く。下のMarkdownの3つも同じ
@router.get("/search")
def search_races(session: Db, where: SearchWhere, page: PageNo = 1):
    """集めた出馬表の検索。"""
    found = race_search.search(session.scalars(select(RaceRow.key)), where, page)
    keys = found.pop("keys")
    rows = {row.key: row for row in session.scalars(select(RaceRow).where(RaceRow.key.in_(keys)))}
    return {**found, "items": [_summary(session, rows[key]) for key in keys]}


@router.post("/import")
def import_markdown(body: MarkdownIn, session: Db):
    try:
        return {"id": predictions.save_race(session, markdown_parser.parse(body.text)).id}
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


# 下の3つは「/{race_id}」より先に置く。後だと「1.md」などが番号として読まれて失敗する
@router.get("/day.md", response_class=PlainTextResponse)
def download_day_markdown(date: str, venue: str, session: Db):
    rows = [row for row in session.scalars(select(RaceRow).where(RaceRow.date == date)) if row.data["venue"] == venue]
    if not rows:
        raise HTTPException(404, "その日・その競馬場の出馬表はありません")
    races = sorted(((Race(**row.data), row.markdown) for row in rows), key=lambda x: x[0].number)
    text = "\n\n".join(f"# {race.venue}{race.number}R {race.name}\n\n{md.strip()}\n" for race, md in races)
    return markdown_file(text, f"{date.replace('-', '')}_{venue}_出馬表.md")


@router.get("/results.md", response_class=PlainTextResponse)
def download_results(date: str, venue: str, session: Db):
    if (text := reviews.results_markdown(session, date, venue)) is None:
        raise HTTPException(404, "その日・その競馬場のレースはありません")
    return markdown_file(text, f"{date.replace('-', '')}_{venue}_レース結果.md")


@router.get("/{race_id}.md", response_class=PlainTextResponse)
def download_markdown(race_id: int, session: Db):
    row = require(session, RaceRow, race_id)
    race = Race(**row.data)
    return markdown_file(row.markdown, f"{race.date.replace('-', '')}_{race.venue}{race.number}R_{race.name}.md")


def _neighbors(session: Db, row: RaceRow) -> dict:
    """同じ日・同じ競馬場の、前と次のレース。集めていない番号は飛ばす。"""
    place = re.compile(r"(.+?)(\d+)R")
    here = place.fullmatch(row.key)
    found = session.execute(select(RaceRow.id, RaceRow.key).where(RaceRow.date == row.date))
    numbers = {int(m[2]): i for i, key in found if here and (m := place.fullmatch(key)) and m[1] == here[1]}
    number = int(here[2]) if here else 0
    before, after = [n for n in numbers if n < number], [n for n in numbers if n > number]

    def link(n: int | None) -> dict | None:
        return None if n is None else {"id": numbers[n], "number": n}

    return {"previous": link(max(before, default=None)), "next": link(min(after, default=None))}


@router.get("/{race_id}")
def get_race(race_id: int, session: Db):
    row = require(session, RaceRow, race_id)
    race = Race(**row.data)
    for runner in race.runners:
        runner.career = []  # 画面では使わないので送らない
    by_provider = {name: predictions.latest(session, race_id, name) for name in ai_queue.NAMES}
    result = session.get(ResultRow, race_id)
    return {
        "id": race_id,
        "race": race.model_dump(),
        "neighbors": _neighbors(session, row),
        "markdown": row.markdown,
        "prediction": prediction_json(predictions.latest(session, race_id)),
        "predictions": {name: prediction_json(p) for name, p in by_provider.items() if p},
        "result": result
        and {
            "outcome": result.outcome,
            "actual_stake": result.actual_stake,
            "actual_payout": result.actual_payout,
            "actual_refund": result.actual_refund,
            "note": result.note,
        },
    }


@router.put("/{race_id}/going")
def set_going(race_id: int, body: GoingIn, session: Db):
    try:
        predictions.set_going(session, require(session, RaceRow, race_id), body.going)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}


@router.post("/{race_id}/predict")
def predict(race_id: int, session: Db, provider: Provider = "claude", model: str | None = None):
    require(session, RaceRow, race_id)
    try:
        model = catalog.check(provider, model)
    except catalog.UnknownModel as error:
        raise HTTPException(422, str(error)) from error
    if reason := ai_queue.problem(provider):
        raise HTTPException(409, reason)
    if ai_queue.waiting_model(session, race_id, provider) not in (None, model):
        raise HTTPException(409, "このレースは、別のモデルで予想を待っています。終わってから頼んでください")
    payload = {"race_id": race_id, "provider": provider, "model": model}
    return {"job": ai_queue.enqueue(session, "predict", payload).id}


@router.put("/{race_id}/result")
def save_result(race_id: int, body: ResultIn, session: Db):
    row = require(session, RaceRow, race_id)
    if not _is_valid(body.outcome, {runner["umaban"] for runner in row.data["runners"]}):
        raise HTTPException(422, "着順・取消・配当を確認してください")
    result = session.get(ResultRow, race_id)
    if not result:
        # 結果を入れた後に作った予想は、答え合わせに使わない
        prediction = predictions.latest(session, race_id)
        result = ResultRow(race_id=race_id, prediction_id=prediction.id if prediction else None)
        session.add(result)
    result.outcome = body.outcome.model_dump()
    result.actual_stake = body.actual_stake
    result.actual_payout = body.actual_payout
    result.actual_refund = body.actual_refund
    result.note = body.note
    return {"ok": True}


def _is_valid(outcome: Outcome, known: set[int]) -> bool:
    order, cancelled = set(outcome.order), set(outcome.cancelled)
    return (
        len(outcome.order) == len(order) == 3
        and order | cancelled <= known
        and not order & cancelled
        and outcome.trifecta_payout >= 0
    )
