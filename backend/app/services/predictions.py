"""レースと予想の保存・読み出し。"""

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector import build, markdown, markdown_parser
from app.domain import Race
from app.models import Prediction, RaceRow
from app.scoring.bets import Plan, build_plan
from app.scoring.engine import Judgment, Scored, score_race
from app.scoring.formula import score_formula

JST = timezone(timedelta(hours=9))


def save_race(session: Session, race: Race, cname: str = "") -> RaceRow:
    """Markdownファイルと DB の両方へ保存する。検査に通らなければ保存しない。"""
    text = markdown.render(race)
    if errors := markdown_parser.validate(text):
        raise ValueError(" / ".join(errors))

    path = Path(os.getenv("RACES_DIR", "/data/races")) / race.file_path
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, "utf-8")
    temporary.replace(path)

    row = session.scalar(select(RaceRow).where(RaceRow.key == race.key))
    if not row:
        row = RaceRow(key=race.key, date=race.date, cname=cname)
        session.add(row)
    row.data, row.markdown, row.cname = race.model_dump(), text, cname or row.cname
    session.flush()
    return row


def set_going(session: Session, row: RaceRow, going: str, announced: bool = False, weather: str = "") -> None:
    """馬場を変え、その馬場での成績を数え直す。announced は、JRAの発表を読んだとき。"""
    race = Race(**row.data)
    has_history = all(runner.career or not runner.recent for runner in race.active)
    if going != race.going and not has_history:
        raise ValueError("貼り付けたデータは馬場を変えられません。変更後のMarkdownを取り込んでください")
    race.going = going
    if announced:
        race.going_assumed, race.weather = False, weather
    build.apply_records(race)
    save_race(session, race)


def save_prediction(
    session: Session,
    race_id: int,
    race: Race,
    judgments: list[Judgment],
    usage: dict,
    input_text: str,
    prompt_hash: str,
    provider: str = "claude",
    prompt_id: int | None = None,
) -> Prediction:
    """採点を確定する。保存した採点は、モデル側で変更を拒む。"""
    scored = score_race(race, judgments)
    prediction = Prediction(
        race_id=race_id,
        race_data=race.model_dump(),
        judgments=[j.model_dump() for j in judgments],
        scored=[x.model_dump() for x in scored],
        prompt_hash=prompt_hash,
        model=usage.get("served_by", ""),
        input_text=input_text,
        usage=usage,
        provider=provider,
        prompt_id=prompt_id,
        popularity=None,
        cancelled=[],
        explanation="",
    )
    prediction.plan = build_plan(race, scored, None).model_dump()
    session.add(prediction)
    session.flush()
    return prediction


def load(prediction: Prediction) -> tuple[Race, list[Scored], dict[int, int]]:
    popularity = {int(k): v for k, v in (prediction.popularity or {}).items()}
    return Race(**prediction.race_data), [Scored(**x) for x in prediction.scored], popularity


def replan(prediction: Prediction) -> Plan:
    """人気や取消が変わったときに、買い目だけを作り直す。"""
    race, scored, popularity = load(prediction)
    plan = build_plan(race, scored, popularity, set(prediction.cancelled or []))
    prediction.plan = plan.model_dump()
    return plan


def formula_plan(prediction: Prediction) -> Plan:
    """比べるための、計算式だけの買い目。"""
    race, _, popularity = load(prediction)
    return build_plan(race, score_formula(race), popularity, set(prediction.cancelled or []))


def clock(date: str, text: str) -> datetime | None:
    """「14時35分」を、その日の時刻（日本時間）にする。読めなければ None。"""
    if not (m := re.match(r"(\d+)時(\d+)分", text)):
        return None
    return datetime.fromisoformat(date).replace(hour=int(m[1]), minute=int(m[2]), tzinfo=JST)


def start_at(race: Race) -> datetime | None:
    return clock(race.date, race.start_time)


def upcoming(session: Session, date: str) -> list[RaceRow]:
    """その日の、発走前のレース。発走の早い順（時刻が分からないレースは最後）。"""
    now, rows = datetime.now(JST), []
    for row in session.scalars(select(RaceRow).where(RaceRow.date == date).order_by(RaceRow.key)):
        start = start_at(Race(**row.data))
        if start is None or start > now:
            rows.append((start is None, start or now, row))
    return [row for *_, row in sorted(rows, key=lambda x: x[:2])]


def latest(
    session: Session,
    race_id: int,
    provider: str | None = None,
    not_after: tuple[datetime | None, ...] = (),
) -> Prediction | None:
    """最後の予想。not_after より後に作られた予想は除く。"""
    query = select(Prediction).where(Prediction.race_id == race_id)
    if provider:
        query = query.where(Prediction.provider == provider)
    for limit in not_after:
        if limit is not None:
            query = query.where(Prediction.created <= limit)
    return session.scalar(query.order_by(Prediction.id.desc()).limit(1))


def latest_before_start(
    session: Session,
    race_id: int,
    race: Race,
    provider: str | None = None,
    limit: datetime | None = None,
) -> Prediction | None:
    """答え合わせに使う予想。発走後に作った予想は使わない。"""
    return latest(session, race_id, provider, (start_at(race), limit))
