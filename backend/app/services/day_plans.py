"""1日分の予想。収集 → AIの採点 → オッズ → 買い目 の順に進める。"""

from datetime import datetime, timedelta
from math import inf

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import Race
from app.llm import catalog
from app.models import DayPlan, DayRow, Job, OddsRow, Prediction, RaceRow, ResultRow
from app.models import Session as SessionFactory
from app.scoring.bets import confidence
from app.scoring.daybets import base_only_reason, points, race_lines, settle_lines, win5_picks
from app.scoring.highpay import apply_budget, race_bets
from app.scoring.tickets import tickets
from app.services import ai_queue, predictions, prompt_store, ticket_odds
from app.services.predictions import JST
from app.status import ACTIVE, MOVING, JobStatus, PlanStage

UNIT = 100  # 1点の金額。予算が余っても増やさない
REDO_AFTER = "redo_after"  # 最初からやり直すときの目印。この番号までの採点は、やり直す前のもの


class CannotRestart(Exception):
    """予想をやり直せない理由。"""


def pending(session: Session, kinds: list[str], date: str | None = None) -> list[Job]:
    jobs = session.scalars(select(Job).where(Job.kind.in_(kinds), Job.status.in_(ACTIVE)))
    return [job for job in jobs if date is None or job.payload.get("date") == date]


def advance() -> None:
    """動いている予想を、1段階ずつ進める。workerが数秒ごとに呼ぶ。"""
    with SessionFactory.begin() as session:
        moving = select(DayPlan).where(DayPlan.stage.in_(MOVING)).with_for_update(skip_locked=True)
        for plan in session.scalars(moving):
            STEPS[plan.stage](session, plan)


def targets(session: Session, plan: DayPlan) -> list[RaceRow]:
    """これから採点するレース。発走後は除く。"""
    return sorted(predictions.upcoming(session, plan.date), key=lambda row: row.key)


def current_score(session: Session, plan: DayPlan, row: RaceRow) -> Prediction | None:
    """この予想で使う採点。最初からやり直す前の採点と、今と違う馬場で付けた採点（ADR 0030）は数えない。"""
    last = predictions.latest(session, row.id, plan.config["provider"])
    if not last or last.id <= plan.config.get(REDO_AFTER, 0):
        return None
    return last if last.race_data["going"] == row.data["going"] else None


def close_limited(session: Session, plan: DayPlan) -> None:
    """枠切れの仕事を閉じ、新しくやり直せるようにする。追加請求にはならない。"""
    ids = {row.id for row in targets(session, plan)}
    for job in session.scalars(select(Job).where(Job.kind == "predict", Job.status == JobStatus.LIMITED)):
        if job.payload.get("race_id") in ids and ai_queue.provider_of(job) == plan.config["provider"]:
            job.status, job.error = JobStatus.FAILED, "やり直しました"


def restart(session: Session, plan: DayPlan) -> DayPlan:
    """同じ条件で、AIの採点から全部やり直す。前の採点は消さない。確定した予想は変えず、新しい予想を作る。"""
    for other in session.scalars(select(DayPlan).where(DayPlan.date == plan.date, DayPlan.stage.in_(MOVING))):
        if other.config["provider"] == plan.config["provider"]:
            raise CannotRestart("この日の予想が動いています。終わるか、止めてからやり直してください")
    has_races = session.scalar(select(RaceRow.id).where(RaceRow.date == plan.date).limit(1))
    if has_races and not targets(session, plan):
        raise CannotRestart("やり直せるレースがありません（すべて発走後です）")
    config = {**plan.config, REDO_AFTER: session.scalar(select(func.max(Prediction.id))) or 0}
    if plan.locked:
        plan = DayPlan(date=plan.date, locked=None)
        session.add(plan)
    plan.config, plan.stage, plan.message = config, PlanStage.COLLECT, "最初からやり直します"
    close_limited(session, plan)
    prepare(session, plan.date)
    session.flush()
    return plan


def today() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d")


def prepare(session: Session, date: str) -> None:
    """採点の前の収集。当日は、前に集めたレースの馬場も取り直す。

    止まった予想の「再開」では使わない（残りだけを続けるつもりで、済んだレースまで採点し直さないため）。
    """
    add_once(session, "day", {"date": date, "refresh": False})
    if date == today():
        add_once(session, "going", {"date": date})


def refresh_going(session: Session, plan: DayPlan) -> None:
    """馬場とオッズを取り直し、馬場が変わったレースだけを採点し直す。前の採点は消さない。"""
    if plan.locked:
        raise CannotRestart("確定した買い目は変えられません")
    if plan.stage != PlanStage.DONE:
        raise CannotRestart("予想が終わってから取り直してください")
    if not targets(session, plan):
        raise CannotRestart("取り直せるレースがありません（すべて発走後です）")
    # 馬場が変わっていないレースまで、プロンプトの違いで採点し直さない
    plan.config = {**plan.config, "rescore": False}
    plan.stage, plan.message = PlanStage.COLLECT, "馬場を取り直します"
    close_limited(session, plan)
    add_once(session, "going", {"date": plan.date})


def going_status(session: Session, plan: DayPlan) -> dict:
    """発走前のレースの馬場。採点したときと違う馬場のレースの数も数える。"""
    tracks: dict[tuple, int] = {}
    stale = 0
    for row in targets(session, plan):
        race = Race(**row.data)
        key = (race.venue, "ダート" if race.surface == "ダート" else "芝", race.going, race.going_assumed, race.weather)
        tracks[key] = tracks.get(key, 0) + 1
        last = predictions.latest(session, row.id, plan.config["provider"])
        stale += bool(last and last.race_data["going"] != race.going)
    names = ("venue", "surface", "going", "assumed", "weather", "races")
    job = _last_job(session, "going", plan.date)
    return {
        "tracks": [dict(zip(names, (*key, n), strict=True)) for key, n in tracks.items()],
        "stale": stale,
        "job": {"status": job.status, "progress": job.progress, "error": job.error} if job else None,
    }


def _last_job(session: Session, kind: str, date: str) -> Job | None:
    jobs = session.scalars(select(Job).where(Job.kind == kind).order_by(Job.id.desc()))
    return next((job for job in jobs if job.payload.get("date") == date), None)


def _failure(job: Job | None) -> str:
    return job.error if job and job.status == JobStatus.FAILED else ""


def _stop(plan: DayPlan, message: str) -> None:
    plan.stage, plan.message = PlanStage.STOPPED, message


def _collect(session: Session, plan: DayPlan) -> None:
    if jobs := pending(session, ["day", "collect", "going"], plan.date):
        running = next((job.progress for job in jobs if job.status == JobStatus.RUNNING), "")
        what = "馬場を取り直しています" if all(job.kind == "going" for job in jobs) else "出馬表を集めています"
        plan.message = f"{what}（残り{len(jobs)}件） {running}".rstrip()
        return
    rows = targets(session, plan)
    if not rows:
        reason = _failure(_last_job(session, "day", plan.date))
        _stop(plan, reason or "予想できるレースがありません（馬番の発表前か、発走後です）")
        return
    provider = plan.config["provider"]
    current = prompt_store.active(session).hash if plan.config.get("rescore") else None
    for row in rows:
        last = current_score(session, plan, row)
        # 採点し直しても、前の採点は消さずに残す（新しい採点を足す）
        if not last or (current and last.prompt_hash != current):
            model = catalog.check(provider, plan.config.get("model"))
            ai_queue.enqueue(session, "predict", {"race_id": row.id, "provider": provider, "model": model})
    plan.stage, plan.message = PlanStage.SCORE, "AIの採点を始めます"


def _score(session: Session, plan: DayPlan) -> None:
    provider, rows = plan.config["provider"], targets(session, plan)
    race_ids = {row.id for row in rows}
    jobs = [
        job
        for job in session.scalars(select(Job).where(Job.kind == "predict").order_by(Job.id))
        if job.payload.get("race_id") in race_ids and ai_queue.provider_of(job) == provider
    ]
    done = sum(1 for row in rows if current_score(session, plan, row))
    progress = f"{done}/{len(rows)}レース"
    if any(job.status in ACTIVE for job in jobs):
        plan.message = f"AIが採点しています（{progress}）"
    elif done < len(rows) and any(job.status == JobStatus.LIMITED for job in jobs):
        _stop(plan, f"AIの枠を使い切りました（{progress}まで完了）。枠が戻ったら「再開」を押してください")
    elif not done:
        error = next((job.error for job in reversed(jobs) if job.error), "")
        _stop(plan, f"採点できたレースがありません。{error}")
    else:
        session.add(Job(kind="odds", payload={"date": plan.date}))
        plan.stage = PlanStage.ODDS
        plan.message = f"{progress}の採点が終わりました。オッズを確認しています"


def _odds(session: Session, plan: DayPlan) -> None:
    if pending(session, ["odds"], plan.date):
        return
    error = _failure(_last_job(session, "odds", plan.date))
    plan.stage = PlanStage.DONE
    notes = [error] if error else []
    old = [
        row
        for row in targets(session, plan)
        if not current_score(session, plan, row) and predictions.latest(session, row.id, plan.config["provider"])
    ]
    if old:
        notes.append(f"{len(old)}レースは採点し直せず、前の採点のまま")
    plan.message = f"予想が終わりました（{'。'.join(notes)}）" if notes else "予想が終わりました"


STEPS = {PlanStage.COLLECT: _collect, PlanStage.SCORE: _score, PlanStage.ODDS: _odds}


def add_once(session: Session, kind: str, payload: dict) -> int:
    for j in pending(session, [kind], payload["date"]):
        return j.id
    j = Job(kind=kind, payload=payload)
    session.add(j)
    session.flush()
    return j.id


def latest_day(session: Session) -> str | None:
    """直前の開催日。集めたレースのうち、今日（日本時間）までで最も新しい日。"""
    today = datetime.now(JST).strftime("%Y-%m-%d")
    return session.scalar(select(func.max(RaceRow.date)).where(RaceRow.date <= today))


def results_status(session: Session, date: str | None) -> dict:
    """結果の集まり具合。日付がなければ、直前の開催日。それもなければ今日。"""
    today = datetime.now(JST).strftime("%Y-%m-%d")
    date = date or latest_day(session) or today
    races = select(func.count()).select_from(RaceRow).where(RaceRow.date == date)
    job = _last_job(session, "results", date)
    return {
        "date": date,
        "today": date == today,
        "races": session.scalar(races),
        "results": session.scalar(races.join(ResultRow, ResultRow.race_id == RaceRow.id)),
        "job": {"status": job.status, "progress": job.progress, "error": job.error} if job else None,
    }


def compute(session: Session, plan: DayPlan, now: datetime | None = None) -> dict:
    now = now or datetime.now(JST)
    c = plan.config
    types = [t for t in c["types"] if t != "WIN5"]
    items, by = [], {}
    for r in session.scalars(select(RaceRow).where(RaceRow.date == plan.date).order_by(RaceRow.key)):
        rc = Race(**r.data)
        base = dict(
            id=r.id,
            key=r.key,
            venue=rc.venue,
            number=rc.number,
            name=rc.name,
            start_time=rc.start_time,
            lines=[],
            points=0,
            amount=0,
            confidence="低",
            skip=True,
            skip_reason="予想なし",
            note="",
            chance=None,
            expected=[],
            honmei=None,
        )
        q = predictions.latest(session, r.id, c["provider"])
        if q:
            race, scored, pop = predictions.load(q)
            out = set(q.cancelled or [])
            level, _, _ = confidence(scored, pop)
            by[(rc.venue, rc.number)] = dict(
                scored=scored, pop=pop, cancelled=out, confidence=level, start=predictions.start_at(rc)
            )
            lines, why, note = [], "WIN5だけを買う設定", ""
            if others := [t for t in types if t != "3連単"]:  # 前に作った予想だけ
                lines, why = race_lines(race, scored, pop, out, c["style"], others)
                note = "" if why else base_only_reason(scored, pop, out, c["style"])
            if "3連単" in types:
                odds = session.get(OddsRow, r.id)
                bets = race_bets(scored, {int(u): float(o) for u, o in odds.win.items()} if odds else {}, out)
                lines, why = [*lines, *bets.lines], "" if lines else bets.skip_reason
                base.update(chance=bets.chance, expected=bets.expected)
            n = points(lines)
            top = min(scored, key=lambda x: x.rank)
            base.update(
                lines=[x.model_dump() for x in lines],
                points=n,
                amount=n * 100,
                confidence=level,
                skip=bool(why),
                skip_reason=why,
                note=note,
                honmei=f"{top.umaban} {top.name}",
                has_pop=bool(pop),
            )
        t = predictions.start_at(rc)
        if t and t <= now:
            base.update(skip=True, skip_reason="発走済み")
        items.append(base)
    # 発走の順に並べる。動画と X の文も、確定したときのこの順で出る。時刻が分からないレースは最後
    items.sort(
        key=lambda x: (at.timestamp() if (at := predictions.clock(plan.date, x["start_time"])) else inf, x["key"])
    )
    budget = max(0, c["budget"] - c["spent"])
    win5 = None
    if "WIN5" in c["types"]:
        win5 = win5_item(session, plan, by, now, budget)
        budget -= win5["amount"] if not win5["skip"] else 0
    items = apply_budget(items, budget)
    total = sum(x["amount"] for x in items if not x["skip"])
    total += win5["amount"] if win5 and not win5["skip"] else 0
    return {
        "items": items,
        "win5": win5,
        "unit": UNIT,
        "total": total,
        "budget": c["budget"],
        "spent": c["spent"],
        "left": c["budget"] - c["spent"] - total,
    }


def win5_item(session: Session, plan: DayPlan, by, now, budget) -> dict:
    d = session.get(DayRow, plan.date)
    info = d.win5 if d else None

    def none(why):
        return dict(legs=[], picks=[], points=0, amount=0, skip=True, skip_reason=why)

    if not info:
        return none("WIN5の対象レースが分からない")
    legs = [by.get((v, n)) for v, n in info["legs"]]
    if not all(legs):
        return dict(none("予想していない対象レースがある"), legs=info["legs"])
    if any(g["start"] and g["start"] - timedelta(minutes=5) <= now for g in legs):
        return dict(none("発売が締め切られている"), legs=info["legs"])
    picks = win5_picks(legs, plan.config["style"])
    if not all(picks):
        return dict(none("選べる馬がいないレースがある"), legs=info["legs"])
    n = 1
    for x in picks:
        n *= len(x)
    over = n * 100 > budget
    return dict(
        legs=info["legs"],
        picks=picks,
        points=n,
        amount=n * 100,
        skip=over,
        skip_reason="予算を超えるため見送り" if over else "",
    )


def settlement(session: Session, plan: DayPlan) -> dict | None:
    """確定した買い目を、結果と突き合わせる。"""
    if not plan.locked:
        return None
    rows, tot = [], dict(stake=0, refund=0, payout=0)
    by_type: dict[str, dict] = {}
    waiting = 0
    for x in plan.locked["items"]:
        if x["skip"]:
            continue
        res = session.get(ResultRow, x["id"])
        if not res or not res.payouts:
            waiting += 1
            continue
        race = Race(**session.get(RaceRow, x["id"]).data)
        waku = {r.umaban: r.waku for r in race.runners if r.waku}
        out = set(res.outcome["cancelled"])
        r = settle_lines(x["lines"], res.payouts, out, waku, plan.locked["unit"])
        rows.append(dict(id=x["id"], key=x["key"], name=x["name"], **r))
        for t in {y["type"] for y in x["lines"]}:
            q = settle_lines([y for y in x["lines"] if y["type"] == t], res.payouts, out, waku, plan.locked["unit"])
            b = by_type.setdefault(t, dict(stake=0, refund=0, payout=0, hits=0))
            for k in b:
                b[k] += q[k]
        for k in tot:
            tot[k] += r[k]
    w, win5 = plan.locked.get("win5"), None
    if w and not w["skip"]:
        d = session.get(DayRow, plan.date)
        info = d.win5 if d else None
        if info and info["winners"] and info["payout"] is not None:
            # 同着で勝ち馬が2頭いるレースは、どちらでも当たり
            hit = all(set(a) & set(b) for a, b in zip(w["picks"], info["winners"], strict=False))
            win5 = dict(hit=hit, stake=w["amount"], payout=info["payout"] if hit else 0, winners=info["winners"])
            tot["stake"] += win5["stake"]
            tot["payout"] += win5["payout"]
        else:
            waiting += 1
    return dict(rows=rows, total=with_profit(tot), by_type=by_type, win5=win5, waiting=waiting)


def with_profit(money: dict) -> dict:
    back, stake = money["payout"] + money["refund"], money["stake"]
    return {**money, "profit": back - stake, "roi": round(back / stake * 100, 1) if stake else None}


def locked_results(session: Session, date: str | None) -> dict:
    """確定した買い目の成績。予想ごとと、その合計。date がなければ全期間。

    答え合わせの「全レースの提案」は、予算で見送ったレースも買ったことにし、WIN5を数えない。確定した買い目とは別のもの。
    """
    query = select(DayPlan).order_by(DayPlan.date.desc(), DayPlan.id.desc())
    if date:
        query = query.where(DayPlan.date == date)
    plans, total = [], dict(stake=0, refund=0, payout=0)
    for plan in session.scalars(query):
        if not (settled := settlement(session, plan)):
            continue
        plans.append(
            dict(
                id=plan.id,
                date=plan.date,
                provider=plan.config["provider"],
                types=plan.config["types"],
                total=settled["total"],
                waiting=settled["waiting"],
            )
        )
        for key in total:
            total[key] += settled["total"][key]
    return dict(plans=plans, total=with_profit(total))


def missing(session: Session, date: str) -> list[dict]:
    """集められなかったレース。同じレースは、最後の結果だけを見る。"""
    have = set(session.scalars(select(RaceRow.cname).where(RaceRow.date == date)))
    last = {
        j.payload["cname"]: j
        for j in session.scalars(select(Job).where(Job.kind == "collect").order_by(Job.id))
        if j.payload.get("date") == date
    }
    return [
        {"label": j.payload.get("label", ""), "error": j.error}
        for c, j in last.items()
        if j.status == JobStatus.FAILED and c not in have
    ]


def with_tickets(bets: dict) -> dict:
    """各レースに、買いやすい形（通常・ボックス・ながし・フォーメーション）を付ける。確定済みの記録は書き換えない。"""
    items = [{**x, "tickets": [t.model_dump() for t in tickets(x["lines"])]} for x in bets["items"]]
    return {**bets, "items": items}


def show(session: Session, plan: DayPlan) -> dict:
    return dict(
        id=plan.id,
        date=plan.date,
        config=plan.config,
        stage=plan.stage,
        message=plan.message,
        locked=bool(plan.locked),
        going=None if plan.locked else going_status(session, plan),
        missing=missing(session, plan.date),
        bets=with_tickets(plan.locked or compute(session, plan)),
        settlement=settlement(session, plan),
        ticket_odds=ticket_odds.show(session, plan),
    )
