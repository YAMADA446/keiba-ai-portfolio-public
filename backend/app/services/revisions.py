"""答え合わせから、プロンプトの直した版を作る仕事（ADR 0016）。

直した版は下書きとして残すだけで、使うかどうかは利用者が決める。追加請求にはしない。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import Race
from app.llm import prompts, revise
from app.llm.revise import SCORING
from app.models import Job, OddsRow, PickRow, Prediction, PromptRow, RaceRow, ResultRow
from app.review import findings
from app.review.settle import Outcome
from app.services import picks, predictions, prompt_store, reviews


class NotReady(Exception):
    """画面にそのまま出せる、直せない理由。"""


def _results(session: Session, date: str | None) -> list[tuple[ResultRow, RaceRow]]:
    """結果のあるレース。新しい順。"""
    query = select(ResultRow, RaceRow).join(RaceRow, RaceRow.id == ResultRow.race_id)
    if date:
        query = query.where(RaceRow.date == date)
    return [(result, race) for result, race in session.execute(query.order_by(RaceRow.date.desc(), RaceRow.key))]


def _label(name: str, hash_: str) -> str:
    return f"{name}（識別 {hash_}）"


def _scoring_material(session: Session, date: str | None, base: prompt_store.Prompt) -> str:
    """答え合わせの画面と同じ予想を使う。人気・オッズ・配当は渡さない。"""
    names = {row.hash: row.name for row in session.scalars(select(PromptRow).where(PromptRow.kind == SCORING))}
    names[base.hash] = base.name
    rows = []
    for result, _ in _results(session, date):
        prediction = session.get(Prediction, result.prediction_id) if result.prediction_id else None
        if not prediction:
            continue
        race, scored, _ = predictions.load(prediction)
        hash_ = prediction.prompt_hash
        rows.append(
            findings.ScoredRace(
                race=race,
                scored=scored,
                order=Outcome(**result.outcome).order,
                version=_label(names.get(hash_, "名前の分からない版"), hash_),
                provider=prediction.provider,
                note=result.note,
            )
        )
    if not rows:
        raise NotReady("予想と結果がそろったレースがありません。結果を集めてから実行してください")
    # 回収率は配当から出る数字なので渡さない。的中した数だけを渡す
    t = reviews.review(session, date)["proposed"]
    bought = (
        f"提案どおり買った場合：{t['races']}レース中{t['hits']}レース的中（買い目の組み立てはプログラムが行う）"
        if t["races"]
        else "提案どおり買った場合：買ったレースなし"
    )
    return findings.scoring_material(rows, _label(base.name, base.hash), bought, prompts.mentions_popularity)


def _pick_material(session: Session, date: str | None, base: prompt_store.Prompt) -> str:
    """結果とオッズのあるレース。今の版で選んだ記録があれば、その判定も付ける。"""
    judged: dict[int, dict] = {}
    for row in session.scalars(select(PickRow).where(PickRow.prompt_hash == base.hash).order_by(PickRow.id)):
        judged.update({x["race_id"]: x for x in row.items})
    rows = []
    for result, race_row in _results(session, date):
        odds = session.get(OddsRow, race_row.id)
        if not odds or not odds.win:
            continue
        outcome = Outcome(**result.outcome)
        race = Race(**race_row.data)
        cancelled = {*outcome.cancelled, *(int(u) for u in odds.cancelled or [])}
        for runner in race.runners:
            runner.cancelled = runner.cancelled or runner.umaban in cancelled
        live = {r.umaban for r in race.active}
        item = judged.get(race_row.id)
        rows.append(
            findings.OddsRace(
                race=race,
                odds={int(u): float(o) for u, o in odds.win.items() if int(u) in live},
                order=outcome.order,
                payout=outcome.trifecta_payout,
                score=item["score"] if item else None,
                picked=item["picked"] if item else None,
                reason=item["reason"] if item else "",
                note=result.note,
            )
        )
    if not rows:
        raise NotReady("オッズと結果がそろったレースがありません。オッズと結果を集めてから実行してください")
    return findings.pick_material(rows, picks.TARGET)


def _material(session: Session, target: str, date: str | None, base: prompt_store.Prompt) -> str:
    return (_scoring_material if target == SCORING else _pick_material)(session, date, base)


def payload(session: Session, target: str, date: str | None, provider: str, model: str | None) -> dict:
    """仕事に残す内容。直す土台（今使っている版）をここで決める。直せないときは NotReady。"""
    if target == SCORING:
        base = prompt_store.active(session)
    else:
        try:
            base = picks.stored_current(session)
        except picks.NotReady as error:
            raise NotReady(str(error)) from error
    _material(session, target, date, base)  # 材料がなければ、ここで断る
    return {
        "provider": provider,
        "model": model,
        "target": target,
        "date": date,
        "prompt_id": base.id,
        "prompt_hash": base.hash,
    }


def _base(session: Session, job: Job) -> prompt_store.Prompt:
    try:
        return prompt_store.pinned(session, job.payload, job.payload["target"])
    except prompt_store.PromptChanged as error:
        raise prompts.AIError(str(error)) from error


def build_request(session: Session, job: Job) -> tuple[dict, dict]:
    base, target = _base(session, job), job.payload["target"]
    try:
        material = _material(session, target, job.payload["date"], base)
    except NotReady as error:
        raise prompts.AIError(str(error)) from error
    return revise.request(target, base.text, material), {"base": base.hash}


def accept(session: Session, job: Job, data) -> None:
    """直した版を下書きとして残す。直す所がなければ、まとめだけを仕事に残す。"""
    base, target = _base(session, job), job.payload["target"]
    out, text = revise.read(target, base.text, data)
    draft = None
    if text is not None:
        scope = job.payload["date"] or "全期間"
        name = f"{target}_答え合わせから直した版{job.id}（{scope}）.md"
        reason = f"答え合わせ（{scope}）から、AIで直した"
        draft = prompt_store.add_draft(session, name, text, revise.note_of(out), base.id, reason, target)
    job.payload = {
        **job.payload,
        "summary": out.summary,
        "held": out.held,
        "draft_version": draft.version if draft else None,
    }


def latest(session: Session) -> dict[str, dict | None]:
    """直す対象ごとの、最後の仕事。画面に状態とまとめを出す。"""
    out: dict[str, dict | None] = dict.fromkeys(revise.TARGETS)
    for job in session.scalars(select(Job).where(Job.kind == "revise").order_by(Job.id)):
        out[job.payload["target"]] = {
            "id": job.id,
            "status": job.status,
            "error": job.error,
            "date": job.payload["date"],
            "summary": job.payload.get("summary", ""),
            "held": job.payload.get("held", []),
            "draft_version": job.payload.get("draft_version"),
        }
    return out
