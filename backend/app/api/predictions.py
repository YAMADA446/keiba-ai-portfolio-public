import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import Db, require
from app.models import Job, Prediction, Session
from app.scoring.engine import marks
from app.scoring.formula import score_formula
from app.services import ai_queue, predictions
from app.status import ACTIVE, JobStatus

router = APIRouter(prefix="/api/predictions")


class PopularityIn(BaseModel):
    popularity: dict[int, int]


class CancelledIn(BaseModel):
    cancelled: list[int]


def prediction_json(prediction: Prediction | None) -> dict | None:
    if not prediction:
        return None
    race, scored, popularity = predictions.load(prediction)
    return {
        "id": prediction.id,
        "provider": prediction.provider,
        "scored": [x.model_dump() for x in scored],
        "marks": marks(scored),
        "plan": prediction.plan,
        "formula": [{"umaban": x.umaban, "rank": x.rank, "total": x.total} for x in score_formula(race)],
        "formula_plan": predictions.formula_plan(prediction).model_dump(),
        "popularity": popularity,
        "cancelled": prediction.cancelled,
        "volatility": prediction.volatility,
        "explanation": prediction.explanation,
        "model": prediction.model,
        "usage": prediction.usage,
        "prompt_hash": prediction.prompt_hash,
        "prompt_id": prediction.prompt_id,
        "created": prediction.created.isoformat(),
    }


def _numbers(prediction: Prediction) -> set[int]:
    return {x["umaban"] for x in prediction.scored}


@router.put("/{prediction_id}/popularity")
def set_popularity(prediction_id: int, body: PopularityIn, session: Db):
    """人気を入れる。採点が保存された後にしか呼べない。"""
    prediction = require(session, Prediction, prediction_id)
    in_range = all(1 <= rank <= 18 for rank in body.popularity.values())
    if not set(body.popularity) <= _numbers(prediction) or not in_range:
        raise HTTPException(422, "馬番か人気順位が正しくありません")
    prediction.popularity = {str(number): rank for number, rank in body.popularity.items()}
    prediction.volatility, prediction.explanation = None, ""
    predictions.replan(prediction)
    if not ai_queue.problem(prediction.provider):
        session.flush()
        payload = {"prediction_id": prediction_id, "provider": prediction.provider}
        ai_queue.enqueue(session, "volatility", payload)
    return prediction_json(prediction)


@router.put("/{prediction_id}/cancelled")
def set_cancelled(prediction_id: int, body: CancelledIn, session: Db):
    prediction = require(session, Prediction, prediction_id)
    if not set(body.cancelled) <= _numbers(prediction):
        raise HTTPException(422, "馬番が正しくありません")
    prediction.cancelled = sorted(set(body.cancelled))
    prediction.explanation = ""
    predictions.replan(prediction)
    return prediction_json(prediction)


@router.post("/{prediction_id}/explain")
def explain(prediction_id: int):
    """AIの説明を、届いた分から順に画面へ送る（SSE）。波乱度がまだなら、先に判定する。"""
    with Session.begin() as session:
        prediction = require(session, Prediction, prediction_id)
        if reason := ai_queue.problem(prediction.provider):
            raise HTTPException(409, reason)
        job_id = ai_queue.request_explanation(session, prediction).id
    headers = {"X-Accel-Buffering": "no", "Cache-Control": "no-cache"}
    return StreamingResponse(_follow(job_id), media_type="text/event-stream", headers=headers)


def _peek(job_id: int) -> tuple[str, str, str]:
    with Session() as session:
        job = session.get(Job, job_id)
        return job.status, job.progress, job.error


def _event(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _follow(job_id: int):
    sent = 0
    while True:
        status, text, error = await asyncio.to_thread(_peek, job_id)
        if status != JobStatus.WAITING and len(text) > sent:
            yield _event({"text": text[sent:]})
            sent = len(text)
        if status not in ACTIVE:
            yield _event({"done": True} if status == JobStatus.DONE else {"error": error})
            return
        yield ": wait\n\n"
        await asyncio.sleep(0.3)
