"""開催日の進み具合。出馬表から動画までの6つの段階と、次にすることを1つ決める（トップの画面に出す）。

ここは読むだけで、仕事を始めない。始めるのは、利用者がボタンを押したときだけ。
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DayPlan, OddsRow, Prediction, RaceRow, VideoRow
from app.services import day_plans, videos
from app.services.predictions import JST, clock
from app.status import ACTIVE, MOVING, JobStatus, PlanStage

# 最後の発走から、結果が確定してページに出るまでの余裕
RESULT_WAIT = timedelta(minutes=15)


class State(StrEnum):
    """段階の状態。値はそのまま画面に出す。"""

    DONE = "完了"
    MOVING = "進行中"
    NEXT = "次にすること"
    PARTIAL = "一部"
    STOPPED = "停止"
    YET = "まだ"
    NONE = "なし"


class Action(StrEnum):
    """次にすること。文とリンク先は画面が決める。"""

    PREDICT = "predict"  # 予想を始める
    WORKING = "working"  # 動いているので待つ
    RESUME = "resume"  # 止まった予想を開く
    LOCK = "lock"  # 買い目を確かめて確定する
    PREVIEW = "preview"  # 予想の動画を作る（作らなくてもよい）
    WAIT = "wait"  # レースが終わるのを待つ
    RESULTS = "results"  # 結果を集める
    VIDEO = "video"  # 結果の入った動画を作る
    REVIEW = "review"  # すべて終わり。答え合わせを見る


@dataclass(frozen=True)
class Facts:
    """1日分の事実。DBから集め、判断は build だけで行う。"""

    date: str
    races: int = 0
    missing: int = 0  # 集められなかったレース
    collecting: bool = False
    scored: int = 0
    odds: int = 0
    last_start: datetime | None = None
    plan_id: int | None = None
    stage: str = ""
    message: str = ""
    bought: int | None = None  # 確定した買い目の合計。確定していなければ None
    results: int = 0
    results_job: str = ""  # 最後に頼んだ「結果を集める」仕事の状態
    results_error: str = ""
    preview_video: bool = False  # 予想の動画がある
    result_video: bool = False  # 結果の入った動画がある
    making_video: bool = False


def build(f: Facts, now: datetime) -> dict:
    """6つの段階と、次にすること。"""
    past = f.date < now.strftime("%Y-%m-%d")
    # 発走時刻が分からないときは、日付が変わるまで終わったことにしない
    settled = _settled(f, past)
    started = past or settled or (f.last_start is not None and now >= f.last_start)
    over = past or (f.last_start is not None and now >= f.last_start + RESULT_WAIT)
    action = _next(f, started, over, settled)
    steps = [
        _cards(f),
        _scores(f),
        _odds(f),
        _lock(f, started),
        _results(f, settled),
        _video(f),
    ]
    target = {
        Action.PREDICT: "採点",
        Action.LOCK: "確定",
        Action.PREVIEW: "動画",
        Action.RESULTS: "結果",
        Action.VIDEO: "動画",
    }.get(action)
    for step in steps:
        if step["label"] == target and step["state"] in (State.YET, State.PARTIAL):
            step["state"] = State.NEXT
    return {
        "date": f.date,
        "plan_id": f.plan_id,
        "steps": steps,
        "next": action,
        "message": f.message if action in (Action.WORKING, Action.RESUME) else "",
        "last_start": f.last_start.strftime("%H:%M") if f.last_start else None,
    }


def _settled(f: Facts, past: bool) -> bool:
    """結果がそろったか。中止などで結果の出ないレースがあっても、翌日に集め終わっていれば先へ進む。"""
    if f.races and f.results >= f.races:
        return True
    return past and f.results > 0 and f.results_job == JobStatus.DONE


def _next(f: Facts, started: bool, over: bool, settled: bool) -> Action:
    if f.collecting or f.stage in MOVING or f.results_job in ACTIVE:
        return Action.WORKING
    if not started:
        if f.plan_id is None:
            return Action.PREDICT
        if f.bought is None:
            return Action.LOCK if f.stage == PlanStage.DONE else Action.RESUME
        if f.making_video:
            return Action.WORKING
        return Action.WAIT if f.preview_video else Action.PREVIEW
    if not settled:
        return Action.RESULTS if over else Action.WAIT
    if f.making_video:
        return Action.WORKING
    # 動画は、確定した買い目からだけ作れる
    return Action.REVIEW if f.result_video or f.bought is None else Action.VIDEO


def _step(label: str, state: State, detail: str = "") -> dict:
    return {"label": label, "state": state, "detail": detail}


def _part(count: int, f: Facts) -> tuple[State, str]:
    """集めたレースのうち、いくつ済んだか。"""
    state = State.YET if count == 0 else State.DONE if count >= f.races else State.PARTIAL
    return state, f"{count}/{f.races}レース" if f.races else ""


def _cards(f: Facts) -> dict:
    count = f"{f.races}レース"
    if f.collecting or f.stage == PlanStage.COLLECT:
        return _step("出馬表", State.MOVING, count)
    if not f.races:
        return _step("出馬表", State.STOPPED if f.stage == PlanStage.STOPPED else State.YET)
    if f.missing:
        return _step("出馬表", State.PARTIAL, f"{count}（集められず {f.missing}）")
    return _step("出馬表", State.DONE, count)


def _scores(f: Facts) -> dict:
    state, detail = _part(f.scored, f)
    if f.stage == PlanStage.SCORE:
        state = State.MOVING
    elif f.stage == PlanStage.STOPPED and f.races and state != State.DONE:
        state = State.STOPPED
    return _step("採点", state, detail)


def _odds(f: Facts) -> dict:
    state, detail = _part(f.odds, f)
    return _step("オッズ", State.MOVING if f.stage == PlanStage.ODDS else state, detail)


def _lock(f: Facts, started: bool) -> dict:
    if f.bought is not None:
        return _step("確定", State.DONE, f"{f.bought:,}円")
    return _step("確定", State.NONE if started else State.YET, "確定していません" if started else "")


def _results(f: Facts, settled: bool) -> dict:
    state, detail = _part(f.results, f)
    if f.results_job in ACTIVE:
        state = State.MOVING
    elif f.results_job == JobStatus.FAILED and not settled:
        detail = f"{detail}　前回：{f.results_error}".strip()
    return _step("結果", state, detail)


def _video(f: Facts) -> dict:
    if f.making_video:
        return _step("動画", State.MOVING)
    if f.result_video:
        return _step("動画", State.DONE, "結果の動画あり")
    if f.preview_video:
        return _step("動画", State.PARTIAL, "予想の動画だけ")
    return _step("動画", State.YET)


def show(session: Session, now: datetime | None = None) -> dict | None:
    """いま見せる開催日の進み具合。まだ何も集めていなければ None。

    今日からの日を、近い順に見る。全部終わった日は、次の開催日があれば飛ばす。これからの日がなければ、直前の開催日。
    """
    now = now or datetime.now(JST)
    today = now.strftime("%Y-%m-%d")
    coming = sorted(
        {
            *session.scalars(select(RaceRow.date).where(RaceRow.date >= today).distinct()),
            *session.scalars(select(DayPlan.date).where(DayPlan.date >= today).distinct()),
        }
    )
    last = session.scalar(select(func.max(RaceRow.date)).where(RaceRow.date < today))
    found = None
    for date in coming or ([last] if last else []):
        day = build(gather(session, date), now)
        found = found or day
        if day["next"] != Action.REVIEW:
            found = day
            break
    if found:
        found["when"] = "今日" if found["date"] == today else "次の開催日" if found["date"] > today else "直前の開催日"
    return found


def _plan_of(session: Session, date: str) -> DayPlan | None:
    """その日の予想から1つ選ぶ。動いているもの、確定したもの、そのほかの順。同じなら新しいもの。"""
    plans = session.scalars(select(DayPlan).where(DayPlan.date == date).order_by(DayPlan.id.desc())).all()
    return min(plans, key=lambda p: 0 if p.stage in MOVING else 1 if p.locked else 2, default=None)


def gather(session: Session, date: str) -> Facts:
    plan = _plan_of(session, date)
    results = day_plans.results_status(session, date)
    job = results["job"] or {}
    ids = select(RaceRow.id).where(RaceRow.date == date)
    scored = select(func.count(Prediction.race_id.distinct())).where(Prediction.race_id.in_(ids))
    if plan:
        scored = scored.where(Prediction.provider == plan.config["provider"])
    texts = session.scalars(select(RaceRow.data["start_time"].as_string()).where(RaceRow.date == date))
    starts = [start for text in texts if (start := clock(date, text or ""))]
    made = (
        list(session.scalars(select(VideoRow).where(VideoRow.plan_id == plan.id, VideoRow.file != ""))) if plan else []
    )
    return Facts(
        date=date,
        races=results["races"],
        missing=len(day_plans.missing(session, date)),
        collecting=bool(day_plans.pending(session, ["day", "collect"], date)),
        scored=session.scalar(scored) or 0,
        odds=session.scalar(select(func.count()).select_from(OddsRow).where(OddsRow.race_id.in_(ids))) or 0,
        last_start=max(starts, default=None),
        plan_id=plan.id if plan else None,
        stage=plan.stage if plan else "",
        message=plan.message if plan else "",
        bought=plan.locked["total"] if plan and plan.locked else None,
        results=results["results"],
        results_job=job.get("status", ""),
        results_error=job.get("error", ""),
        preview_video=any(not video.results for video in made),
        result_video=any(video.results for video in made),
        making_video=bool(plan) and videos.busy(session, plan.id),
    )
