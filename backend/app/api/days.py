"""1日の予想の API。"""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update

from app.llm import catalog
from app.models import DayPlan, Job, RaceRow, Session
from app.scoring.daybets import DAY_STYLE, DAY_TYPES, STYLES
from app.services import ai_queue, day_plans, progress, ticket_odds
from app.services.predictions import JST
from app.status import MOVING, JobStatus, PlanStage

router = APIRouter(prefix="/api")


class Config(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    budget: int = Field(ge=100, le=1_000_000)
    spent: int = Field(0, ge=0)
    provider: Literal["claude", "chatgpt", "gemini"] = "claude"
    model: str | None = None  # 採点に使うモデル。None ならそのAIの既定
    style: str = DAY_STYLE  # 1日の予想は大穴狙いだけ。ほかの方針は受け付けない
    types: list[str] = Field(min_length=1)
    rescore: bool = False  # 今のプロンプトで採点していないレースを、採点し直す

    @field_validator("date")
    @classmethod
    def _date(cls, v):
        datetime.strptime(v, "%Y-%m-%d")
        return v

    @field_validator("style")
    @classmethod
    def _style(cls, v):
        if v not in STYLES:
            raise ValueError("方針が正しくありません")
        return v

    @model_validator(mode="after")
    def _model(self):
        self.model = catalog.check(self.provider, self.model)
        return self

    @field_validator("types")
    @classmethod
    def _types(cls, v):
        if set(v) - set(DAY_TYPES):
            raise ValueError("券種が正しくありません")
        return [t for t in DAY_TYPES if t in v]


class DateOnly(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    refresh: bool = False


@router.get("/options")
def options():
    return {"types": DAY_TYPES, "styles": [{"name": k, "band": v} for k, v in STYLES.items()]}


@router.post("/days/collect")
def day_collect(body: DateOnly):
    with Session.begin() as session:
        return {"job": day_plans.add_once(session, "day", body.model_dump())}


@router.post("/days/odds")
def day_odds(body: DateOnly):
    with Session.begin() as session:
        return {"job": day_plans.add_once(session, "odds", {"date": body.date})}


@router.post("/days/results")
def day_results(body: DateOnly):
    with Session.begin() as session:
        return {"job": day_plans.add_once(session, "results", {"date": body.date})}


@router.get("/days/latest")
def latest_day():
    with Session() as session:
        return {"date": day_plans.latest_day(session)}


@router.get("/days/progress")
def day_progress():
    """トップに出す、開催日の進み具合。読むだけで、仕事は始めない。"""
    with Session() as session:
        return progress.show(session)


@router.get("/days/results")
def results_status(date: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None):
    with Session() as session:
        return day_plans.results_status(session, date)


def get_plan(session, plan_id: int) -> DayPlan:
    plan = session.get(DayPlan, plan_id, with_for_update=True)
    if not plan:
        raise HTTPException(404, "見つかりません")
    return plan


@router.post("/plans")
def create(body: Config):
    why = ai_queue.problem(body.provider)
    if why:
        raise HTTPException(409, why)
    with Session.begin() as session:
        day_plans.prepare(session, body.date)
        plan = DayPlan(
            date=body.date,
            config=body.model_dump(exclude={"date"}),
            stage=PlanStage.COLLECT,
            message="出馬表を集めます",
            locked=None,
        )
        session.add(plan)
        session.flush()
        return {"id": plan.id}


@router.get("/plans")
def list_plans():
    with Session() as session:
        return [
            dict(id=plan.id, date=plan.date, config=plan.config, stage=plan.stage, locked=bool(plan.locked))
            for plan in session.scalars(select(DayPlan).order_by(DayPlan.id.desc()).limit(200))
        ]


@router.get("/plans/{plan_id}")
def get_day_plan(plan_id: int):
    with Session() as session:
        plan = session.get(DayPlan, plan_id)
        if not plan:
            raise HTTPException(404, "見つかりません")
        return day_plans.show(session, plan)


@router.put("/plans/{plan_id}")
def change(plan_id: int, body: Config):
    """方針・券種・予算だけを変える。AIの採点はやり直さない。"""
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        if plan.locked:
            raise HTTPException(409, "確定した買い目は変えられません")
        same_model = body.model == catalog.check(body.provider, plan.config.get("model"))
        if body.date != plan.date or body.provider != plan.config["provider"] or not same_model:
            raise HTTPException(422, "日付・AI・モデルを変えるときは、新しく予想してください")
        # やり直しの目印は残す。消すと、再開したときに前の採点を使ってしまう
        redo = {k: v for k, v in plan.config.items() if k == day_plans.REDO_AFTER}
        plan.config = {**body.model_dump(exclude={"date"}), **redo}
        return day_plans.show(session, plan)


@router.post("/plans/{plan_id}/resume")
def resume(plan_id: int):
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        if plan.stage != PlanStage.STOPPED:
            raise HTTPException(409, "止まっている予想ではありません")
        why = ai_queue.problem(plan.config["provider"])
        if why:
            raise HTTPException(409, why)
        day_plans.close_limited(session, plan)
        day_plans.add_once(session, "day", {"date": plan.date, "refresh": False})
        plan.stage, plan.message = PlanStage.COLLECT, "再開します"
        return {"ok": True}


@router.post("/plans/{plan_id}/restart")
def restart(plan_id: int):
    """同じ条件で、AIの採点から全部やり直す。"""
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        why = ai_queue.problem(plan.config["provider"])
        if why:
            raise HTTPException(409, why)
        try:
            return {"id": day_plans.restart(session, plan).id}
        except day_plans.CannotRestart as error:
            raise HTTPException(409, str(error)) from error


@router.post("/plans/{plan_id}/going")
def refresh_going(plan_id: int):
    """馬場とオッズを取り直し、馬場が変わったレースだけを採点し直す（ADR 0030）。"""
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        if why := ai_queue.problem(plan.config["provider"]):
            raise HTTPException(409, why)
        try:
            day_plans.refresh_going(session, plan)
        except day_plans.CannotRestart as error:
            raise HTTPException(409, str(error)) from error
        return {"ok": True}


@router.post("/plans/{plan_id}/stop")
def stop(plan_id: int):
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        if plan.stage not in MOVING:
            raise HTTPException(409, "動いていません")
        ids = {r.id for r in session.scalars(select(RaceRow).where(RaceRow.date == plan.date))}
        for j in session.scalars(select(Job).where(Job.kind == "predict", Job.status == JobStatus.WAITING)):
            if j.payload.get("race_id") in ids and j.payload.get("provider", "claude") == plan.config["provider"]:
                j.status, j.error = JobStatus.FAILED, "取り消しました"
        session.execute(
            update(Job)
            .where(Job.kind == "collect", Job.status == JobStatus.WAITING)
            .values(status=JobStatus.FAILED, error="取り消しました")
        )
        plan.stage, plan.message = PlanStage.STOPPED, "止めました"
        return {"ok": True}


@router.post("/plans/{plan_id}/lock")
def lock(plan_id: int):
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        if plan.locked:
            raise HTTPException(409, "すでに確定しています")
        if plan.stage != PlanStage.DONE:
            raise HTTPException(409, "予想が終わってから確定してください")
        b = day_plans.compute(session, plan)
        if all(x["skip"] for x in b["items"]) and (not b["win5"] or b["win5"]["skip"]):
            raise HTTPException(409, "買うレースがありません")
        plan.locked = {**b, "locked_at": datetime.now(JST).isoformat(timespec="minutes")}
        return day_plans.show(session, plan)


@router.post("/plans/{plan_id}/odds")
def plan_odds(plan_id: int):
    """確定した買い目の、今のオッズを取得する。"""
    with Session.begin() as session:
        plan = get_plan(session, plan_id)
        try:
            return {"job": ticket_odds.request(session, plan)}
        except ticket_odds.CannotFetch as error:
            raise HTTPException(409, str(error)) from error
