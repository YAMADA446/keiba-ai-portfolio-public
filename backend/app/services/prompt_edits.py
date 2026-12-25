"""利用者の指示でプロンプトを直す対話と、メインバージョンへの昇格（ADR 0019）。

1回のやり取りが仕事1つ（edit）。AIの質問に答えると、それまでのやり取りを付けた次の仕事を作る。
直した版はマイナーバージョンの下書きで、使うかどうかは利用者が決める。追加請求にはしない。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import edit, prompts
from app.models import Job, PromptRow
from app.services import picks, prompt_store
from app.status import ACTIVE, JobStatus


class NotReady(Exception):
    """画面にそのまま出せる、直せない理由。"""


def _base_of(session: Session, target: str, prompt_id: int | None) -> prompt_store.Prompt:
    """直す土台。None なら今使っている版。ファイルを使っているときは、先にDBの版として残す。"""
    if prompt_id is not None:
        if not (found := prompt_store.get(session, prompt_id, target)):
            raise LookupError("その種類のプロンプトではありません")
        return found
    if target == prompt_store.PICK_KIND:
        try:
            return picks.stored_current(session)
        except picks.NotReady as error:
            raise NotReady(str(error)) from error
    using = prompt_store.active(session, target)
    if using.id is None:
        using = prompt_store.keep(session, using.name, using.text, target)
        prompt_store.use(session, using.id, target)
    return using


def _last(session: Session, target: str) -> Job | None:
    jobs = session.scalars(select(Job).where(Job.kind == "edit").order_by(Job.id.desc()))
    return next((job for job in jobs if job.payload["target"] == target), None)


def _add(session: Session, payload: dict) -> Job:
    job = Job(kind="edit", payload=payload)
    session.add(job)
    session.flush()
    return job


def start(session: Session, target: str, prompt_id: int | None, text: str, provider: str, model: str | None) -> Job:
    """新しい指示を出す。前の質問に答えていなければ、そのやり取りはやめたことになる。"""
    base = _base_of(session, target, prompt_id)
    session.get(PromptRow, base.id, with_for_update=True)  # 同時に押されても、1つずつ調べる
    last = _last(session, target)
    if last and last.status in ACTIVE:
        raise NotReady("前の指示を処理しています。終わるまで待ってください")
    return _add(
        session,
        {
            "provider": provider,
            "model": model,
            "target": target,
            "prompt_id": base.id,
            "prompt_hash": base.hash,
            "turns": [{"who": "user", "text": text}],
        },
    )


def check_retry(session: Session, job: Job) -> None:
    """やり直せるのは最後のやり取りだけ。新しい指示と並べて、AIの枠を二重に使わない。"""
    if _last(session, job.payload["target"]).id != job.id:
        raise NotReady("この後に新しい指示があるので、やり直せません。「プロンプト」の画面で指示を書いてください")


def provider_of(session: Session, job_id: int) -> str:
    job = session.get(Job, job_id)
    if not job or job.kind != "edit":
        raise LookupError("やり取りが見つかりません")
    return job.payload["provider"]


def reply(session: Session, job_id: int, text: str) -> Job:
    """AIの質問に答える。同じ土台とAIで続ける。"""
    job = session.get(Job, job_id, with_for_update=True)  # 二重に押しても、仕事を2つ作らない
    if not job or job.kind != "edit":
        raise LookupError("やり取りが見つかりません")
    last = _last(session, job.payload["target"])
    if job.status != JobStatus.DONE or not job.payload.get("questions") or last.id != job.id:
        raise NotReady("答えを待っている質問ではありません")
    keys = ("provider", "model", "target", "prompt_id", "prompt_hash")
    turns = [
        *job.payload["turns"],
        {"who": "ai", "questions": job.payload["questions"]},
        {"who": "user", "text": text},
    ]
    return _add(session, {**{k: job.payload[k] for k in keys}, "turns": turns})


def _pinned(session: Session, job: Job) -> prompt_store.Prompt:
    try:
        return prompt_store.pinned(session, job.payload, job.payload["target"])
    except prompt_store.PromptChanged as error:
        raise prompts.AIError(str(error)) from error


def build_request(session: Session, job: Job) -> tuple[dict, dict]:
    base = _pinned(session, job)
    return edit.request(job.payload["target"], base.text, job.payload["turns"]), {"base": base.hash}


def accept(session: Session, job: Job, data) -> None:
    """質問なら仕事に残して答えを待つ。直した版なら、マイナーバージョンの下書きとして残す。"""
    base, target, turns = _pinned(session, job), job.payload["target"], job.payload["turns"]
    out, text = edit.read(target, base.text, turns, data)
    draft = None
    if text is not None:
        reason = f"修正の指示：{turns[0]['text']}"
        draft = prompt_store.add_minor(session, base.id, text, edit.note_of(out, turns), reason)
    job.payload = {
        **job.payload,
        "questions": out.questions,
        "summary": out.summary,
        "held": out.held,
        "draft_id": draft.id if draft else None,
    }


def _brief(session: Session, prompt_id: int | None) -> dict | None:
    row = session.get(PromptRow, prompt_id) if prompt_id else None
    return {"id": row.id, "label": row.label, "name": row.name} if row else None


def latest(session: Session) -> dict[str, dict | None]:
    """種類ごとの、最後のやり取り。"""
    out = {}
    for target in edit.TARGETS:
        job = _last(session, target)
        out[target] = job and {
            "id": job.id,
            "status": job.status,
            "error": job.error,
            "provider": job.payload["provider"],
            "base": _brief(session, job.payload["prompt_id"]),
            "turns": job.payload["turns"],
            "questions": job.payload.get("questions", []),
            "summary": job.payload.get("summary", ""),
            "held": job.payload.get("held", []),
            "draft": _brief(session, job.payload.get("draft_id")),
        }
    return out


def promote(session: Session, prompt_id: int) -> PromptRow:
    """マイナーバージョンと同じ中身で、次のメインバージョンを作り、使う版（レース選びは本命）にする。"""
    row = session.get(PromptRow, prompt_id, with_for_update=True)
    if not row:
        raise LookupError("そのプロンプトはありません")
    if not prompt_store.can_promote(session, row):
        raise NotReady("マイナーバージョンではないか、もうメインバージョンになっています")
    main = prompt_store.add_main(session, row)
    if row.kind == prompt_store.PICK_KIND:
        if row.challenger:  # 同じ中身の版を、本命と挑戦で並べない
            picks.choose(session, "挑戦", None)
        picks.choose(session, "本命", main.id)
    else:
        prompt_store.use(session, main.id, row.kind)
    return main
