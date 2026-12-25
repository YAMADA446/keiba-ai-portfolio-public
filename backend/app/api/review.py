from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.api.deps import Db
from app.services import day_plans, reviews, trend, yearly

router = APIRouter(prefix="/api")


@router.get("/review")
def get_review(session: Db, date: str | None = None):
    return {**reviews.review(session, date), "locked": day_plans.locked_results(session, date)}


@router.get("/review/trend")
def get_trend(session: Db):
    return trend.trend(session)


@router.get("/review/yearly")
def get_yearly(session: Db):
    return yearly.years(session)


@router.get("/review.md", response_class=PlainTextResponse)
def download_review(date: str, session: Db):
    filename = quote(date.replace("-", "") + "_結果と反省.md")
    return PlainTextResponse(
        reviews.to_markdown(reviews.review(session, date), date, day_plans.locked_results(session, date)),
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
