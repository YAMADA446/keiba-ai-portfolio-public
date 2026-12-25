"""AIの仕事の待ち行列。実行は、Mac上の橋渡し（bridge/）が行う。"""

import os
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import Race
from app.llm import catalog, prompts
from app.models import Job, Prediction, RaceRow
from app.scoring.bets import Plan
from app.services import picks, predictions, prompt_store, videos
from app.status import ACTIVE, JobStatus

AI_KINDS = ("predict", "volatility", "explain", "merge", "pick", "script", "revise", "edit")
# 追加請求で続けられる仕事。まとめる仕事は回答が長く見積もりが当てにならないので、枠が戻るのを待つ
# レースを選ぶ仕事（pick）は1日分のデータを渡し長くなるので、同じく枠が戻るのを待つ
# 答え合わせからプロンプトを直す仕事（revise）は材料が長く、急がないので、追加請求にしない（ADR 0016）
# 利用者の指示でプロンプトを直す仕事（edit）も、同じく追加請求にしない（ADR 0019）
# 動画の台本（script）は急がないので、追加請求にしない（ADR 0011）
PAYABLE_KINDS = ("predict", "volatility", "explain")
BRIDGE_KINDS = (*AI_KINDS, "login")
NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini"}
MAX_USD = 1.0  # 追加請求の1回あたりの上限
PAUSED = set(filter(None, os.getenv("AI_PAUSED", "").split(",")))  # 使わないAI。機能は残す
OFFLINE_AFTER_SECONDS = 20
DISCONNECTED = "接続を解除しています。「AIアカウント」の画面で接続すると使えます"


@dataclass
class BridgeState:
    """橋渡しから届いた最新の状態。"""

    last_seen: float | None = None
    providers: dict[str, str] = field(default_factory=dict)
    paid_key: bool = False
    login_cancels: list[int] = field(default_factory=list)
    disconnected: set[str] = field(default_factory=set)  # 接続を解除したAI。正本はDB（connections.py）

    @property
    def alive(self) -> bool:
        return self.last_seen is not None and time.monotonic() - self.last_seen < OFFLINE_AFTER_SECONDS

    def touch(self) -> None:
        self.last_seen = time.monotonic()


bridge = BridgeState()


def problem(provider: str) -> str:
    """使えない理由。空なら使える。"""
    if provider in PAUSED:
        return "休止中"
    if provider in bridge.disconnected:
        return DISCONNECTED
    if not bridge.alive:
        return "AIの橋渡しが動いていません。ターミナルで ./start.sh を実行してください"
    return bridge.providers.get(provider, "状態を確認中です。少し待ってください")


def status() -> dict:
    return {
        "alive": bridge.alive,
        "paid_key": bridge.alive and bridge.paid_key,
        "max_usd": MAX_USD,
        "providers": [
            {
                "id": key,
                "name": name,
                "problem": problem(key),
                "paused": key in PAUSED,
                "connected": key not in bridge.disconnected,
            }
            for key, name in NAMES.items()
        ],
    }


def provider_of(job: Job) -> str:
    return job.payload.get("provider", "claude")


def estimate_usd(request: dict) -> float:
    """追加請求の目安。1文字を約1トークンとみて、多めに見積もる。"""
    input_cost = (len(request["system"]) + len(request["prompt"])) * 8 / 1e6
    output_cost = 8000 * 20 / 1e6
    return round(input_cost + output_cost, 2)


def enqueue(session: Session, kind: str, payload: dict) -> Job:
    """同じ仕事が残っていれば、それを使う（枠を二重に使わない）。"""
    # 選ぶ仕事と直す仕事（revise・edit）は、使うプロンプトを payload に持つ。台本は動画のプロンプトを videos.start が決める
    if kind in AI_KINDS and kind not in ("pick", "script", "revise", "edit"):
        payload = {**payload, **prompt_store.pin(session, kind, payload)}
    # 予想は、同じレース・同じAIの仕事があればモデルが違っても使う（枠を二重に使わない）
    same = {k: v for k, v in payload.items() if not (kind == "predict" and k == "model")}
    for job in session.scalars(select(Job).where(Job.kind == kind, Job.status.in_(ACTIVE))):
        if all(job.payload.get(key) == value for key, value in same.items()):
            return job
    job = Job(kind=kind, payload=payload)
    session.add(job)
    session.flush()
    return job


def request_explanation(session: Session, prediction: Prediction) -> Job:
    """説明文の仕事。人気が入っていて波乱度がまだなければ、波乱度を先に積む。

    人気はオッズの自動取り込み（jra_tasks.apply_odds）でも入るが、そこでは波乱度を頼まない（読み直しのたびに
    全レースで枠を使わないため）。橋渡しは番号の小さい順に1つずつ処理するので、波乱度の判定ができれば、
    説明文はそれを使う。判定が失敗・枠切れなら、説明文は波乱度なしで書く（待たない）。
    人気がまだなければ、波乱度は頼まない（人気の割れ方を見られない）。
    同じ人気で失敗・枠切れになった波乱度が残っていれば、頼み直さない（1回押すたびに枠を2回使わない）。
    """
    payload = {"prediction_id": prediction.id, "provider": prediction.provider}
    if prediction.popularity and prediction.volatility is None and not _volatility_stuck(session, prediction):
        enqueue(session, "volatility", payload)
    return enqueue(session, "explain", payload)


def _volatility_stuck(session: Session, prediction: Prediction) -> bool:
    """今の人気で頼んだ波乱度が、最後に失敗か枠切れになったか。やり直しは、処理の状況の画面から行う。"""
    for job in session.scalars(select(Job).where(Job.kind == "volatility").order_by(Job.id.desc())):
        if job.payload.get("prediction_id") != prediction.id:
            continue
        asked = (job.payload.get("snapshot") or {}).get("popularity")
        return job.status in (JobStatus.FAILED, JobStatus.LIMITED) and asked == prediction.popularity
    return False


def waiting_model(session: Session, race_id: int, provider: str) -> str | None:
    """同じレース・同じAIで、待ち中か処理中の予想のモデル。なければ None。"""
    for job in session.scalars(select(Job).where(Job.kind == "predict", Job.status.in_(ACTIVE))):
        if job.payload.get("race_id") == race_id and provider_of(job) == provider:
            return job.payload.get("model") or catalog.default(provider)
    return None


def build_request(session: Session, job: Job) -> tuple[dict, dict]:
    """AIへの依頼と、依頼した時点の内容（回答が届いたときに食い違いを調べる）。"""
    request, snapshot = _build_request(session, job)
    return {**request, "model": model_for(session, job)}, snapshot


def model_for(session: Session, job: Job) -> str | None:
    """使うモデル。波乱度と説明は、採点と同じモデルで続ける。選んでいなければ、そのAIの既定。"""
    provider = provider_of(job)
    if "model" in job.payload:
        return catalog.check(provider, job.payload["model"])
    if job.kind in ("volatility", "explain"):
        prediction = session.get(Prediction, job.payload["prediction_id"])
        model = catalog.model_of(provider, prediction.usage or {}, prediction.model)
        if model:
            return model
    return catalog.default(provider)


def _build_request(session: Session, job: Job) -> tuple[dict, dict]:
    if job.kind == "pick":  # 採点のプロンプトは使わない。人気・オッズを渡すので、採点の依頼とは分ける
        return picks.build_request(session, job)
    if job.kind == "script":  # 確定した予想を話し言葉にするだけ。採点のプロンプトは使わない
        try:
            return videos.build_request(session, job)
        except videos.NotReady as error:
            raise prompts.AIError(str(error)) from error
    if job.kind == "revise":  # 終わったレースの答え合わせからプロンプトを直す。採点の依頼ではない
        from app.services import revisions

        return revisions.build_request(session, job)
    if job.kind == "edit":  # 利用者の指示でプロンプトを直す。採点の依頼ではない
        from app.services import prompt_edits

        return prompt_edits.build_request(session, job)
    rules = prompt_store.pinned(session, job.payload)
    if job.kind == "merge":  # 土台は、依頼したときに使っていたプロンプト
        return prompts.merge_request(rules.text, job.payload["materials"]), {"base": rules.hash}
    if job.kind == "predict":
        race = Race(**session.get(RaceRow, job.payload["race_id"]).data)
        return prompts.judge_request(race, rules.text), {"race": race.model_dump(), "hash": rules.hash}

    prediction = session.get(Prediction, job.payload["prediction_id"])
    race, scored, popularity = predictions.load(prediction)
    plan = Plan(**prediction.plan)
    snapshot = {"plan": prediction.plan, "popularity": prediction.popularity}
    if job.kind == "volatility":
        return prompts.volatility_request(race, scored, plan, popularity, rules.text), snapshot
    request = prompts.explain_request(race, scored, plan, popularity, prediction.volatility, rules.text)
    return request, {**snapshot, "volatility": prediction.volatility}


def accept(session: Session, job: Job, text: str, data: dict | None, usage: dict) -> None:
    """回答を検査して保存する。問題があれば AIError を出し、何も保存しない。"""
    # 循環する読み込みを避けるため、ここで読む
    from app.services.jra_tasks import apply_odds

    snapshot = job.payload["snapshot"]
    if job.kind == "pick":
        picks.accept(session, job, data, usage)
        return
    if job.kind == "script":
        try:
            videos.accept(session, job, data, usage)
        except videos.NotReady as error:
            raise prompts.AIError(str(error)) from error
        return
    if job.kind == "revise":
        from app.services import revisions

        revisions.accept(session, job, data)
        return
    if job.kind == "edit":
        from app.services import prompt_edits

        prompt_edits.accept(session, job, data)
        return
    if job.kind == "merge":
        try:
            base = prompt_store.pinned(session, job.payload).text
        except prompt_store.PromptChanged as error:
            raise prompts.AIError(str(error)) from error
        out = prompts.read_merge(base, data)
        note = "\n".join([*(f"変えた点：{x}" for x in out.changes), *(f"省いたもの：{x}" for x in out.removed)])
        names = "、".join(m["name"] for m in job.payload["materials"])
        base_id = job.payload.get("prompt_id")
        reason = f"AIでまとめた（資料：{names}）"
        prompt_store.add_draft(session, f"AIでまとめた版{job.id}（{names}）.md", out.prompt, note, base_id, reason)
        # 資料の全文は残さない（名前だけ残す）。失敗したときは、やり直せるよう残す
        payload = {k: v for k, v in job.payload.items() if k != "materials"}
        job.payload = {**payload, "names": [m["name"] for m in job.payload["materials"]]}
        return
    if job.kind == "predict":
        race = Race(**snapshot["race"])
        judgments = prompts.read_judgments(race, data)
        # 選んだモデルを残す（モデルごとのトークンの実績に使う）
        # 一覧はここで調べ直さない（渡した後に一覧が変わっても、届いた採点は保存する）
        requested = job.payload["model"] if "model" in job.payload else catalog.default(provider_of(job))
        usage = {**usage, "requested_model": requested}
        predictions.save_prediction(
            session,
            job.payload["race_id"],
            race,
            judgments,
            usage,
            prompts.judge_input(race),
            snapshot["hash"],
            provider_of(job),
            job.payload.get("prompt_id"),
        )
        apply_odds(session, job.payload["race_id"])
        return

    prediction = session.get(Prediction, job.payload["prediction_id"])
    if any(getattr(prediction, key) != value for key, value in snapshot.items()):
        raise prompts.AIError("途中で人気か取消が変わりました。もう一度実行してください")
    if job.kind == "volatility":
        prediction.volatility = prompts.read_volatility(data)
    elif not text.strip():
        raise prompts.AIError("AIの説明が空でした")
    else:
        prediction.explanation = text


def hold_waiting(session: Session, limited: Job) -> None:
    """枠がないまま、残りのレースを次々に試さない。"""
    for job in session.scalars(select(Job).where(Job.kind == "predict", Job.status == JobStatus.WAITING)):
        if provider_of(job) == provider_of(limited) and not job.payload.get("paid"):
            job.status, job.error = JobStatus.LIMITED, "AIの枠を使い切ったため、待っています"
