"""1日の予想を解説する動画（ADR 0011）。

1. 確定した買い目から、場面（見出し・表・材料）をプログラムで作る
2. AIが台本を書く（仕事 script。月額プランの枠。追加請求にはしない）
3. workerが、VOICEVOX で読み上げ、ffmpeg で動画にする（仕事 video）

採点・印・買い目は変えない。YouTube へのアップは利用者が行う。
"""

import os
import re
import shutil
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import Race
from app.llm import catalog, revise
from app.models import DayPlan, Job, Prediction, PromptRow, RaceRow, ResultRow, VideoRow
from app.models import Session as SessionFactory
from app.scoring.engine import marks
from app.scoring.tickets import tickets
from app.services import predictions, prompt_store, video_settings
from app.status import ACTIVE, JobStatus
from app.video import bgm, render
from app.video.cards import Card, RaceFacts, RaceResult, cards, japanese_date, mentions_popularity
from app.video.layout import read as read_layout
from app.video.script import read_script, script_request, speakable, stored

ODDS_LIKE = re.compile(r"\d\s*倍")  # 「3.2倍」のような、オッズの数字


class NotReady(Exception):
    """画面にそのまま出せる、作れない理由。"""


def video_dir() -> Path:
    return Path(os.getenv("VIDEO_DIR", "/data/videos"))


def asset_dir() -> Path:
    return Path(os.getenv("ASSET_DIR", "/data/assets"))


def upload_dir() -> Path:
    """画面から取り込んだ素材（ADR 0021）。利用者がフォルダに置いた素材（asset_dir）には書かない。"""
    return Path(os.getenv("ASSET_UPLOAD_DIR", "/data/uploads"))


def _prediction(session: Session, plan: DayPlan, race_id: int) -> Prediction | None:
    """確定したときの予想。確定の後に採点し直したものは使わない。"""
    locked_at = datetime.fromisoformat(plan.locked["locked_at"]) if plan.locked.get("locked_at") else None
    return predictions.latest(session, race_id, plan.config["provider"], (locked_at,))


def race_facts(session: Session, plan: DayPlan, item: dict) -> RaceFacts | None:
    prediction = _prediction(session, plan, item["id"])
    row = session.get(RaceRow, item["id"])
    if not prediction or not row:
        return None
    race, scored, _ = predictions.load(prediction)
    names = {s.umaban: s.name for s in scored}
    by_mark = {mark: [(n, names[n]) for n in nums] for mark, nums in marks(scored).items() if nums}
    top = [n for mark in ("◎", "○", "▲") for n, _ in by_mark.get(mark, [])]
    reasons = {s.umaban: s.reason for s in scored if s.umaban in top}
    return RaceFacts(
        key=item["key"],
        venue=race.venue,
        number=race.number,
        name=race.name,
        marks=by_mark,
        reasons=reasons,
        umaban=frozenset(r.umaban for r in race.runners),
        tickets=[f"{t.type} {t.form} {t.label}（{t.points}点）" for t in tickets(item["lines"])],
        points=item["points"],
        amount=item["amount"],
        volatility=(prediction.volatility or {}).get("level", ""),
        ranks={s.umaban: s.rank for s in scored},
    )


def settled(session: Session, plan: DayPlan) -> dict | None:
    """答え合わせ。結果が1つもなければ None。"""
    # 循環する読み込みを避けるため、ここで読む（day_plans → ai_queue → videos）
    from app.services import day_plans

    out = day_plans.settlement(session, plan)
    return out if out and (out["rows"] or out["win5"]) else None


def race_results(session: Session, out: dict) -> dict[str, RaceResult]:
    found = {}
    for row in out["rows"]:
        result, race_row = session.get(ResultRow, row["id"]), session.get(RaceRow, row["id"])
        names = {r.umaban: r.name for r in Race(**race_row.data).runners}
        order = [(n, names.get(n, "")) for n in result.outcome.get("order", [])[:3]]
        found[row["key"]] = RaceResult(
            order=order,
            trifecta_payout=result.outcome.get("trifecta_payout"),
            hit=row["hit"],
            stake=row["stake"],
            refund=row["refund"],
            payout=row["payout"],
        )
    return found


def bought_races(session: Session, plan: DayPlan) -> list[tuple[dict, RaceFacts]]:
    """確定した買い目のうち、買うレース（買い目と、予想の記録）。"""
    if not plan.locked:
        raise NotReady("買い目を確定してから、動画を作ってください")
    bought = [x for x in plan.locked["items"] if not x["skip"]]
    races = [(x, f) for x in bought if (f := race_facts(session, plan, x))]
    if len(races) != len(bought):
        raise NotReady("確定した買い目に、予想の記録が見つからないレースがあります")
    return races


def post_facts(session: Session, video: VideoRow) -> dict | None:
    """X にポストする文の材料。文は画面（lib/post.ts）が作る。記録が足りなければ None。"""
    plan = session.get(DayPlan, video.plan_id)
    try:
        races = bought_races(session, plan)
    except NotReady:
        return None
    out = settled(session, plan) if video.results else None
    rows = {r["key"]: {"hit": r["hit"], "payout": r["payout"]} for r in out["rows"]} if out else {}
    win5, win5_result = plan.locked.get("win5"), out["win5"] if out else None
    return dict(
        date=plan.date,
        style=plan.config["style"],
        results=video.results,
        kind=video.kind,
        races=[
            dict(
                venue=f.venue,
                number=f.number,
                name=f.name,
                marks=f.marks,
                types=list(dict.fromkeys(line["type"] for line in item["lines"])),
                points=f.points,
                amount=f.amount,
                result=rows.get(f.key),
            )
            for item, f in races
        ],
        win5=dict(
            points=win5["points"],
            amount=win5["amount"],
            result={"hit": win5_result["hit"], "payout": win5_result["payout"]} if win5_result else None,
        )
        if win5 and not win5["skip"]
        else None,
        amount=plan.locked["total"],
        total=dict(profit=out["total"]["profit"], roi=out["total"]["roi"], waiting=out["waiting"]) if out else None,
    )


SCOPES = {"day": "この日", "all": "全期間"}


def _reflection(session: Session, job: Job) -> dict:
    """プロンプトを直した仕事1件を、動画で話せる形にする。人気・オッズに触れる文と、プロンプトの中身は入れない。"""
    target, version = job.payload["target"], job.payload["draft_version"]
    draft = None
    if version:
        draft = session.scalars(
            select(PromptRow).where(PromptRow.kind == target, PromptRow.version == version, PromptRow.minor == 0)
        ).first()
    reasons = revise.reasons_of(draft.note) if draft else []
    raw = [job.payload["summary"], *reasons, *job.payload["held"]]
    said = [speakable(x) for x in raw]
    status = "まだ使っていません"
    if draft and draft.active:
        status = "今使っている版"
    elif draft and draft.challenger:
        status = "今の版と並べて試す版"
    return dict(
        job=job.id,
        target=target,
        scope=job.payload["date"] or "全期間",
        created=job.created.isoformat(timespec="minutes"),
        edits=len(reasons),
        version=version,
        status=status,
        summary=said[0],
        changes=[x for x in said[1 : 1 + len(reasons)] if x],
        held=[x for x in said[1 + len(reasons) :] if x],
        left_out=any("".join(x.split()) != "".join(y.split()) for x, y in zip(raw, said, strict=True)),
    )


def reflections(session: Session, plan: DayPlan) -> dict[str, list[dict]]:
    """動画に入れられる反省。範囲（その日・全期間）ごとに、予想とレース選びの最後に終わった1件ずつ。"""
    last: dict[tuple[str, str], Job] = {}
    query = select(Job).where(Job.kind == "revise", Job.status == JobStatus.DONE).order_by(Job.id)
    for job in session.scalars(query):
        date = job.payload["date"]
        if date in (plan.date, None):
            last["day" if date else "all", job.payload["target"]] = job
    return {
        scope: [_reflection(session, last[scope, t]) for t in revise.TARGETS if (scope, t) in last] for scope in SCOPES
    }


def review_material(session: Session, plan: DayPlan, scope: str) -> dict:
    """答え合わせと反省の写し。動画に残すので、後で反省や版の使い方が変わっても、同じ場面になる。"""
    from app.services import reviews  # 循環する読み込みを避ける（reviews → ai_queue → videos）

    found = reflections(session, plan)[scope]
    if not found:
        raise NotReady(
            f"{SCOPES[scope]}の反省がまだありません。「答え合わせ」の画面で、プロンプトをAIで直してから作ってください"
        )
    return {"accuracy": reviews.review(session, plan.date)["accuracy"], "reflections": found}


def plan_cards(
    session: Session,
    plan: DayPlan,
    with_results: bool = False,
    review: dict | None = None,
    yearly: dict | None = None,
) -> list[Card]:
    races = [facts for _, facts in bought_races(session, plan)]
    out = settled(session, plan) if with_results else None
    if with_results and not out:
        raise NotReady("まだ結果がありません。結果を集めてから作ってください")
    return cards(
        plan.date,
        plan.config["style"],
        plan.config["types"],
        races,
        plan.locked.get("win5"),
        plan.locked["total"],
        race_results(session, out) if out else None,
        out,
        review,
        yearly,
        tuple(plan.locked.get("note", ())),
    )


def cards_of(session: Session, video: VideoRow) -> list[Card]:
    """頼まれた動画の場面。その年の収支は、頼んだときの写しを使う（ADR 0026）。前の日の結果が後で増えても、台本とずれない。"""
    asked = select(Job).where(Job.kind == "script").order_by(Job.id.desc())
    payload = next((j.payload for j in session.scalars(asked) if j.payload.get("video_id") == video.id), {})
    plan = session.get(DayPlan, video.plan_id)
    return plan_cards(session, plan, video.results, video.review, payload.get("yearly"))


def busy(session: Session, plan_id: int) -> bool:
    ids = set(session.scalars(select(VideoRow.id).where(VideoRow.plan_id == plan_id)))
    jobs = session.scalars(select(Job).where(Job.kind.in_(("script", "video")), Job.status.in_(ACTIVE)))
    return any(j.payload.get("video_id") in ids for j in jobs)


def start(
    session: Session,
    plan: DayPlan,
    provider: str,
    with_results: bool = False,
    model: str | None = None,
    instruction: str = "",
    reflection: str | None = None,
    hold: bool = False,
) -> VideoRow:
    """台本を頼む。同じ予想の動画を作っている間は、重ねて頼まない。

    reflection（day/all）を渡すと、結果に加えて、答え合わせとプロンプトの反省も入れる（ADR 0017）。
    model は台本を書くモデル（None なら既定）。instruction は話し方などの希望。
    hold なら、台本ができたところで止める。確かめてから、利用者が動画を作る（ADR 0024）。
    """
    instruction = instruction.strip()
    if mentions_popularity(instruction) or ODDS_LIKE.search(
        unicodedata.normalize("NFKC", instruction)
    ):  # 話しても検査で落ちるので、AIの枠を使う前に知らせる
        raise NotReady("指示に、人気・オッズの言葉は使えません（動画では人気・オッズを話しません）")
    with_results = with_results or reflection is not None
    plan_cards(session, plan, with_results)  # 作れない理由は、AIの枠を使う前に知らせる
    if busy(session, plan.id):
        raise NotReady("この予想の動画を作っています。終わるまで待ってください")
    from app.services import yearly  # 循環する読み込みを避ける（yearly → day_plans → ai_queue → videos）

    review = review_material(session, plan, reflection) if reflection else None
    video = VideoRow(plan_id=plan.id, provider=provider, results=with_results, review=review)
    session.add(video)
    session.flush()
    prompt = prompt_store.active(session, prompt_store.VIDEO_KIND)
    payload = {
        "video_id": video.id,
        "provider": provider,
        "model": model,
        "instruction": instruction,
        "hold": hold,
        "yearly": yearly.balance(session, plan, with_results),  # その年の収支の写し。なければ None
        # 頼んだ後で版を切り替えても、この台本は変わらない
        "prompt_id": prompt.id,
        "prompt_hash": prompt.hash,
    }
    session.add(Job(kind="script", payload=payload))
    return video


def build_request(session: Session, job: Job) -> tuple[dict, dict]:
    video = session.get(VideoRow, job.payload["video_id"])
    found = cards_of(session, video)
    try:
        system = prompt_store.pinned(session, job.payload, prompt_store.VIDEO_KIND).text
    except prompt_store.PromptChanged as error:
        raise NotReady(str(error)) from error
    return script_request(found, job.payload.get("instruction", ""), system), {"cards": [c.id for c in found]}


def accept(session: Session, job: Job, data, usage: dict) -> None:
    """台本を検査して残し、動画を作る仕事を足す（台本で止めるように頼まれていれば、足さない）。"""
    video = session.get(VideoRow, job.payload["video_id"])
    found = cards_of(session, video)
    out = read_script(found, data)
    # scenes は辞書なので、並び（order）も別に残す（JSONB はキーの並びを保たない）
    video.script = {
        "title": out.title,
        "order": [s.id for s in out.scenes],
        "scenes": stored(out),
    }
    video.title, video.model, video.usage = out.title, usage.get("served_by", ""), usage
    if not job.payload.get("hold"):
        session.add(Job(kind="video", payload={"video_id": video.id}))


def check_changeable(session: Session, video: VideoRow) -> None:
    """台本や動画を変えてよいか。作っている間と、YouTube へ上げている間（待ちも含む）は変えない。"""
    from app.services import youtube  # 循環する読み込みを避ける（youtube → videos）

    if busy(session, video.plan_id):
        raise NotReady("この予想の動画を作っています。終わるまで待ってください")
    try:
        youtube.check_not_uploading(session, video)
    except youtube.YoutubeError as error:
        raise NotReady(str(error)) from error


def rerender(session: Session, video: VideoRow) -> Job:
    """台本はそのままで、動画だけ作り直す（立ち絵を置いた後や、VOICEVOX を起動した後）。"""
    if not video.script:
        raise NotReady("台本がまだありません")
    check_changeable(session, video)
    job = Job(kind="video", payload={"video_id": video.id})
    session.add(job)
    session.flush()
    return job


def make(video_id: int, log) -> None:
    """worker が呼ぶ。読み上げと組み立てには数分かかる。"""
    with SessionFactory() as session:
        video = session.get(VideoRow, video_id)
        plan = session.get(DayPlan, video.plan_id)
        found, script = cards_of(session, video), video.script
        date, style, kind = plan.date, plan.config["style"], video.kind
        # 読み方・レイアウト・声と BGM は、組み立てるときのものを使う（直してから「動画だけ作り直す」で効く）
        readings, chosen = video_settings.readings_map(session), video_settings.active_layout(session)
        sound, accents = video_settings.current_sound(session), video_settings.accents_map(session)
    layout = read_layout(chosen["settings"])
    # 台本の後で結果が増えた、など。台本と場面が合わないまま作らない
    # 並びは比べない（PostgreSQL の JSONB は、キーの並びを保たない）。作るときは場面の並びどおりに読む
    if {c.id for c in found} != set(script["scenes"]):
        raise NotReady("台本を書いた後で、場面が変わりました。もう一度「動画を作る」を押してください")
    name = f"{date}_{video_id}.mp4"
    with tempfile.TemporaryDirectory() as work:
        built = render.build(
            found,
            script["scenes"],
            Path(work),
            Path(work) / name,
            asset_dir(),
            log,
            layout=layout,
            uploads=upload_dir(),
            readings=readings,
            sound=sound,
            accents=accents,
        )
        video_dir().mkdir(parents=True, exist_ok=True)
        shutil.move(built.file, video_dir() / name)
    text = render.description(
        date,
        style,
        built.chapters,
        render.character_credit(asset_dir(), upload_dir()) if layout.characters else "",
        kind,
        bgm.credits(asset_dir(), upload_dir()) if sound.bgm_volume else [],
        render.background_credit(upload_dir()) if layout.use_background else "",
    )
    with SessionFactory.begin() as session:
        video = session.get(VideoRow, video_id)
        video.file, video.duration, video.description = name, built.duration, text
        video.layout = chosen
        video.script = {k: v for k, v in script.items() if k != "pending"}  # 直した台本が動画に入った


def _ordered(script: dict | None) -> dict | None:
    """画面に出す台本。場面を、話す順に並べ直す。"""
    if not script:
        return script
    order = script.get("order") or list(script["scenes"])
    return {
        "title": japanese_date(script["title"]),
        "scenes": {k: script["scenes"][k] for k in order if k in script["scenes"]},
    }


def is_pending(video: VideoRow) -> bool:
    """台本を直した後、動画をまだ作り直していないか。ファイルは、直す前の台本のまま。"""
    return bool(video.file and (video.script or {}).get("pending"))


def _state(jobs: list[Job], video: VideoRow) -> tuple[str, str]:
    """今の段階と、失敗したときの理由。jobs はこの動画の仕事（新しい順）。"""
    last = jobs[0] if jobs else None
    if last and last.status in ACTIVE:
        step = "台本" if last.kind == "script" else "動画"
        return f"{step}を作っています", last.progress if last.kind == "video" else ""
    if last and last.status in (JobStatus.FAILED, JobStatus.LIMITED):
        if video.file:  # 前に作った動画は残っている
            return "完成", f"作り直しに失敗しました：{last.error}"
        return "失敗", last.error
    if video.file:
        return "完成", ""
    if video.script:
        return "台本の確認待ち", "台本ができました。「台本を確かめる」で試し見をして、よければ動画を作ります。"
    return "未完成", ""


def _prompt_of(session: Session, asked: dict) -> dict | None:
    """台本に使ったプロンプトの版。版を管理する前の動画は None。"""
    row = session.get(PromptRow, asked["prompt_id"]) if asked.get("prompt_id") else None
    return {"id": row.id, "label": row.label, "name": row.name} if row else None


def _record(session: Session, video: VideoRow, mine: list[Job]) -> dict:
    """画面に出す動画1本。mine はこの動画の仕事（新しい順）。"""
    state, detail = _state(mine, video)
    asked = next((j.payload for j in mine if j.kind == "script"), {})
    return dict(
        id=video.id,
        results=video.results,
        kind=video.kind,
        state=state,
        detail=detail,
        title=japanese_date(video.title),  # 書き方をそろえる前の動画もある
        description=japanese_date(video.description),
        file=bool(video.file),
        duration=video.duration,
        script=_ordered(video.script),
        edited="original" in (video.script or {}),  # 画面で台本を直した
        pending=is_pending(video),
        provider=video.provider,
        # 回答したモデル。まだ届いていないか失敗したときは、頼んだモデル。分からなければ空
        model=catalog.name_of(video.provider, video.model or asked.get("model")),
        instruction=asked.get("instruction", ""),
        prompt=_prompt_of(session, asked),
        layout=(video.layout or {}).get("name", ""),  # できた動画に使ったレイアウト。記録がなければ空
        created=video.created.isoformat(timespec="minutes"),
    )


def _jobs_of(session: Session) -> dict[int, list[Job]]:
    """動画の番号 → その動画の仕事（新しい順）。"""
    found: dict[int, list[Job]] = {}
    for job in session.scalars(select(Job).where(Job.kind.in_(("script", "video"))).order_by(Job.id.desc())):
        found.setdefault(job.payload.get("video_id"), []).append(job)
    return found


def listing(session: Session, plan_id: int) -> list[dict]:
    jobs = _jobs_of(session)
    rows = session.scalars(select(VideoRow).where(VideoRow.plan_id == plan_id).order_by(VideoRow.id.desc()))
    return [_record(session, video, jobs.get(video.id, [])) for video in rows]


def detail(session: Session, video: VideoRow) -> dict:
    """詳細の画面に出す動画1本。busy は、同じ予想の動画を作っている間（作り直しを頼めない）。"""
    return dict(
        **_record(session, video, _jobs_of(session).get(video.id, [])),
        plan_id=video.plan_id,
        date=session.get(DayPlan, video.plan_id).date,
        busy=busy(session, video.plan_id),
    )


def file_of(video: VideoRow) -> Path | None:
    path = video_dir() / video.file if video.file else None
    return path if path and path.exists() else None
