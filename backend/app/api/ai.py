"""AIの橋渡し（bridge/）とのやり取り。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.llm import catalog, prompts
from app.models import Job, Prediction, Session
from app.services import ai_queue, connections, prompt_store, voicevox
from app.services.ai_queue import AI_KINDS, BRIDGE_KINDS, MAX_USD, NAMES, PAYABLE_KINDS, bridge, provider_of
from app.status import ACTIVE, JobStatus

router = APIRouter(prefix="/api/ai")


class Beat(BaseModel):
    providers: dict[str, str] = {}
    paid_key: bool = False


class VoicevoxResult(BaseModel):
    action: Literal["start", "stop"]
    ok: bool
    message: str = Field("", max_length=2000)


class Claim(BaseModel):
    restart: bool = False


class Chunk(BaseModel):
    text: str


class Done(BaseModel):
    text: str = ""
    data: dict | None = None
    usage: dict = {}


class Fail(BaseModel):
    error: str
    limit: bool = False


class Pay(BaseModel):
    confirm: bool
    max_usd: float


class Login(BaseModel):
    provider: str
    device: bool = False


class Connection(BaseModel):
    connected: bool


@router.get("/status")
def get_status():
    return ai_queue.status()


@router.get("/models")
def models():
    """予想に選べるモデルと、おすすめ、1レースの採点あたりのトークン（実績の平均）。"""
    with Session() as session:
        rows = session.execute(select(Prediction.provider, Prediction.model, Prediction.usage))
        return catalog.listing(catalog.usage_by_model(rows))


@router.post("/beat")
def beat(body: Beat):
    bridge.touch()
    bridge.providers, bridge.paid_key = body.providers, body.paid_key
    # 画面で頼まれた VOICEVOX の起動・停止（あれば1つ）を、橋渡しに渡す
    return {"ok": True, "voicevox": voicevox.take()}


@router.post("/voicevox")
def voicevox_result(body: VoicevoxResult):
    """橋渡しが、VOICEVOX の起動・停止の結果を返す。"""
    bridge.touch()
    voicevox.report(body.action, body.ok, body.message)
    return {"ok": True}


@router.post("/claim")
def claim(body: Claim):
    """橋渡しに、次の仕事を1つ渡す。"""
    bridge.touch()
    with Session.begin() as session:
        if body.restart:  # 途中で止まったAIの仕事は、勝手にやり直さない
            session.execute(
                update(Job)
                .where(Job.kind.in_(BRIDGE_KINDS), Job.status == JobStatus.RUNNING)
                .values(status=JobStatus.FAILED, error="橋渡しが途中で止まりました")
            )
        if bridge.login_cancels:
            return {"cancel_login": bridge.login_cancels.pop(0)}
        connections.halt_disconnected(session)
        job = session.scalar(
            select(Job)
            .where(Job.kind.in_(BRIDGE_KINDS), Job.status == JobStatus.WAITING)
            .order_by(Job.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not job:
            return None
        return _start_login(job) if job.kind == "login" else _start_ai(session, job)


def _start_login(job: Job) -> dict:
    job.status, job.progress = JobStatus.RUNNING, "ログイン画面を開いています"
    return {
        "id": job.id,
        "login": True,
        "provider": job.payload["provider"],
        "device": bool(job.payload.get("device")),
    }


def _start_ai(session: DbSession, job: Job) -> dict | None:
    try:
        request, snapshot = ai_queue.build_request(session, job)
    except Exception as error:
        job.status, job.error = JobStatus.FAILED, f"{type(error).__name__}: {error}"
        return None
    # 追加請求の承認は、この1回で使い切る
    paid, provider = bool(job.payload.get("paid")), provider_of(job)
    payload = {key: value for key, value in job.payload.items() if key != "paid"}
    job.status, job.payload = JobStatus.RUNNING, {**payload, "snapshot": snapshot, "was_paid": paid}
    note = "（追加請求）" if paid else ""
    job.progress = "" if job.kind == "explain" else f"{NAMES[provider]}が考えています{note}"
    result = {"id": job.id, **request, "provider": provider}
    return {**result, "paid": True, "max_usd": MAX_USD} if paid else result


def _running(session: DbSession, job_id: int) -> Job:
    job = session.get(Job, job_id, with_for_update=True)
    if not job or job.kind not in BRIDGE_KINDS or job.status != JobStatus.RUNNING:
        raise HTTPException(409, "この仕事は処理中ではありません")
    return job


@router.post("/{job_id}/chunk")
def chunk(job_id: int, body: Chunk):
    bridge.touch()
    with Session.begin() as session:
        job = _running(session, job_id)
        if job.kind == "explain":
            job.progress += body.text
        elif job.kind == "login":
            job.progress = body.text
    return {"ok": True}


@router.post("/{job_id}/done")
def done(job_id: int, body: Done):
    bridge.touch()
    with Session.begin() as session:
        job = _running(session, job_id)
        if job.kind == "login":
            job.status, job.progress = JobStatus.DONE, body.text  # リンクとコードは残さない
            return {"ok": True}
        if body.usage.get("paid_usd") is not None:
            job.payload = {**job.payload, "paid_usd": body.usage["paid_usd"]}
        try:
            ai_queue.accept(session, job, body.text, body.data, body.usage)
            job.status = JobStatus.DONE
            job.progress = body.text if job.kind == "explain" else "完了"
        except prompts.AIError as error:
            job.status, job.error = JobStatus.FAILED, str(error)
    return {"ok": True}


@router.post("/{job_id}/fail")
def fail(job_id: int, body: Fail):
    bridge.touch()
    with Session.begin() as session:
        job = _running(session, job_id)
        if job.kind == "login":
            job.progress = ""
        # 枠切れでも、自動で追加請求には切り替えない
        limited = body.limit and not job.payload.get("was_paid")
        job.status, job.error = JobStatus.LIMITED if limited else JobStatus.FAILED, body.error
        if limited and job.kind == "predict":
            ai_queue.hold_waiting(session, job)
    return {"ok": True}


def _payable(session: DbSession, job_id: int) -> Job:
    job = session.get(Job, job_id, with_for_update=True)
    if not job or job.kind not in AI_KINDS or job.status != JobStatus.LIMITED:
        raise HTTPException(409, "枠切れの仕事ではありません")
    if job.kind not in PAYABLE_KINDS:
        raise HTTPException(409, "この仕事は追加請求にしません。枠が戻ってから「やり直す」を押してください")
    if provider_of(job) != "claude":
        raise HTTPException(409, "追加請求はClaudeだけに対応しています")
    if provider_of(job) in bridge.disconnected:
        raise HTTPException(409, ai_queue.DISCONNECTED)
    if not ai_queue.status()["paid_key"]:
        raise HTTPException(409, ".env に ANTHROPIC_API_KEY がないか、橋渡しが動いていません")
    return job


@router.get("/{job_id}/offer")
def offer(job_id: int):
    """追加請求で続ける場合の条件を返す。この時点では何も実行しない。"""
    with Session() as session:
        return {"id": job_id, "estimate_usd": _estimate(session, _payable(session, job_id)), "max_usd": MAX_USD}


def _estimate(session: DbSession, job: Job) -> float:
    """追加請求の目安。上限を超えるなら、承認させない。"""
    try:
        request, _ = ai_queue.build_request(session, job)
    except (prompt_store.PromptChanged, prompts.AIError) as error:
        raise HTTPException(409, str(error)) from error
    estimate = ai_queue.estimate_usd(request)
    if estimate > MAX_USD:
        raise HTTPException(409, f"目安が約${estimate:.2f}で、上限の${MAX_USD:.2f}を超えるため、追加請求できません")
    return estimate


@router.post("/{job_id}/pay")
def pay(job_id: int, body: Pay):
    """利用者が確認した1回だけ、追加請求を許す。"""
    with Session.begin() as session:
        job = _payable(session, job_id)
        if not body.confirm or body.max_usd != MAX_USD:
            raise HTTPException(422, "追加請求の確認が必要です")
        _estimate(session, job)
        job.payload = {**{k: v for k, v in job.payload.items() if k != "snapshot"}, "paid": True}
        job.status, job.error, job.progress = JobStatus.WAITING, "", ""
    return {"ok": True}


@router.put("/providers/{provider}/connection")
def set_connection(provider: str, body: Connection):
    """このアプリでAIを使うかどうか。Mac のログインは変えない（ADR 0025）。"""
    if provider not in NAMES:
        raise HTTPException(422, "AIの種類が正しくありません")
    (connections.connect if body.connected else connections.disconnect)(provider)
    return {"ok": True}


@router.post("/login")
def login(body: Login):
    if body.provider not in NAMES:
        raise HTTPException(422, "AIの種類が正しくありません")
    if body.provider in ai_queue.PAUSED | bridge.disconnected or not bridge.alive:
        raise HTTPException(409, ai_queue.problem(body.provider))
    with Session.begin() as session:
        # やり直せるよう、前のログインは取り消す
        session.execute(
            update(Job)
            .where(Job.kind == "login", Job.status.in_(ACTIVE))
            .values(status=JobStatus.FAILED, error="新しいログインに切り替えました", progress="")
        )
        payload = {"provider": body.provider, "device": body.device}
        return {"job": ai_queue.enqueue(session, "login", payload).id}


@router.post("/{job_id}/cancel_login")
def cancel_login(job_id: int):
    with Session.begin() as session:
        job = session.get(Job, job_id, with_for_update=True)
        if not job or job.kind != "login" or job.status not in ACTIVE:
            raise HTTPException(409, "動いているログインではありません")
        job.status, job.error, job.progress = JobStatus.FAILED, "取り消しました", ""
        bridge.login_cancels.append(job_id)
    return {"ok": True}
