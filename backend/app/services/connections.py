"""AIの接続と解除（ADR 0025）。このアプリが使うかどうかだけを決め、Mac のログインには触れない。"""

import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AiDisconnected, DayPlan, Job
from app.models import Session as SessionFactory
from app.services.ai_queue import BRIDGE_KINDS, bridge, provider_of
from app.status import JobStatus, PlanStage

STOPPED = "AIの接続を解除したため、止めました"
_switching = threading.Lock()  # 解除と接続が重なっても、DBとメモリを食い違わせない


def load(session: Session) -> None:
    """起動のときに、前に解除したAIを読む。"""
    bridge.disconnected = set(session.scalars(select(AiDisconnected.provider)))


def disconnect(provider: str) -> None:
    """処理中の1件はそのまま終わらせ、待っている仕事は止める。"""
    with _switching, SessionFactory.begin() as session:
        if not session.get(AiDisconnected, provider):
            session.add(AiDisconnected(provider=provider))
        _halt(session, {provider})
        bridge.disconnected.add(provider)  # 保存が終わる前から、新しい仕事を渡さない


def connect(provider: str) -> None:
    """止めた仕事は、勝手に始めない（利用者が「再開」か「やり直す」を押す）。"""
    with _switching:
        with SessionFactory.begin() as session:
            if row := session.get(AiDisconnected, provider):
                session.delete(row)
                _halt(session, {provider})  # 解除中に足された仕事も始めない
        bridge.disconnected.discard(provider)


def halt_disconnected(session: Session) -> None:
    """解除と入れ違いに worker が足した仕事も、橋渡しに渡す前に止める。"""
    if bridge.disconnected:
        _halt(session, bridge.disconnected)


def _halt(session: Session, providers: set[str]) -> None:
    # 予想を先に止める。仕事だけ止めると、途中までの採点で買い目を作ってしまう
    scoring = select(DayPlan).where(
        DayPlan.stage.in_((PlanStage.COLLECT, PlanStage.SCORE)),
        DayPlan.config["provider"].as_string().in_(providers),
    )
    for plan in session.scalars(scoring.with_for_update()):
        plan.stage = PlanStage.STOPPED
        plan.message = f"{STOPPED}。接続してから「再開」を押してください"
    waiting = select(Job).where(Job.kind.in_(BRIDGE_KINDS), Job.status == JobStatus.WAITING).with_for_update()
    for job in session.scalars(waiting):
        if provider_of(job) in providers:
            job.status, job.error = JobStatus.FAILED, STOPPED
