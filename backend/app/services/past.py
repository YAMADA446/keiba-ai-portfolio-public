"""過去のレース結果を月ごとに集め、画面で検索できるようにする（ADR 0007）。

ここで集めた人気とオッズは、大穴レースの傾向の分析と、結果を見る画面だけに使う。採点とAIへの依頼には渡さない。
ページは保存せず、必要な項目だけをDBに入れる。止まっても、取り終えたレースは読み直さない。
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.collector import parse as P
from app.domain import Race
from app.models import Job, PastMonth, PastRace, RaceRow, ResultRow, Session
from app.services import race_search
from app.services.predictions import JST
from app.status import ACTIVE

TOP = "pw01skl00999999/B3"  # 過去レース結果検索。ここから「前年」「前月」のリンクをたどる
RESULTS, ODDS = "/JRADB/accessS.html", "/JRADB/accessO.html"
FIRST = "1997-01"  # 検索ページで選べる最初の年
MAX_MONTHS = 240


def this_month() -> str:
    return datetime.now(JST).strftime("%Y-%m")


def months_between(start: str, end: str) -> list[str]:
    """start〜end の月。新しい順（たどるページが少なくて済む）。"""
    y, m = map(int, end.split("-"))
    out = []
    while f"{y:04}-{m:02}" >= start:
        out.append(f"{y:04}-{m:02}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def _get(client, path: str, cname: str) -> str:
    return client.get(path, cname, 0, keep=False)


def _remember(links: dict[str, str]) -> None:
    """ページにあった月のリンクを覚える。識別子は自分で作らない。"""
    with Session.begin() as s:
        for ym, cname in links.items():
            row = s.get(PastMonth, ym)
            if not row:
                s.add(PastMonth(ym=ym, cname=cname))
            elif not row.cname:
                row.cname = cname


def month_page(client, ym: str) -> str:
    with Session() as s:
        row = s.get(PastMonth, ym)
        known = row.cname if row else ""
    if known:
        page = _get(client, RESULTS, known)
        _remember(P.parse_month_links(page))
        return page
    page = _get(client, RESULTS, TOP)
    for _ in range(MAX_MONTHS):
        links = P.parse_month_links(page)
        _remember(links)
        if ym in links:
            page = _get(client, RESULTS, links[ym])
            _remember(P.parse_month_links(page))
            return page
        # 目当ての月より新しい中で、いちばん近い月へ進む（「前年」で年をまたぎ、「前月」で近づく）
        closer = [k for k in links if k > ym]
        if not closer:
            break
        page = _get(client, RESULTS, links[min(closer)])
    raise ValueError(f"{ym}の結果のページが見つかりません")


def _finished(month: PastMonth | None, with_odds: bool, with_details: bool) -> bool:
    return bool(month and month.done and (month.odds or not with_odds) and (month.details or not with_details))


def _has_details(data: dict) -> bool:
    return any(r.get("horse_id") for r in data.get("runners") or [])


def _add_details(saved: dict, page: dict) -> dict:
    """保存済みの結果に、走りの中身だけを足す。前からある値は変えない。着順が違うときは足さずに止める。"""

    def order(data: dict) -> list:
        return [(r["umaban"], r["place"]) for r in data.get("runners") or []]

    if order(saved) != order(page):
        raise ValueError("保存済みの着順と、ページの着順が違います")
    runners = [
        {**old, **{k: new[k] for k in P.RUN_DETAILS}}
        for old, new in zip(saved["runners"], page["runners"], strict=True)
    ]
    return {**saved, "runners": runners}


def collect_month(client, ym: str, with_odds: bool, log, with_details: bool = False) -> int:
    """1か月分を集める。新しく読んだレース（またはオッズか走りの中身を足したレース）の数を返す。

    with_details は、前に集めたレースに馬名・タイムなどを足すとき。新しく読むレースには、いつも入る。
    読めないページがあれば、そこで止めて失敗にする。月は「取り終わり」にせず、頼み直すと残りから続ける。
    """
    if ym >= this_month():
        raise ValueError(f"{ym}は終わっていない月です。先月までにしてください")
    with Session() as s:
        if _finished(s.get(PastMonth, ym), with_odds, with_details):
            return 0
    page = month_page(client, ym)
    days = [c for c in P.parse_links(page, "pw01srl") if P.meeting_date(c)[:7] == ym]
    if not days:
        raise ValueError(f"{ym}の開催日が見つかりません")
    n, seen = 0, set()
    for i, day in enumerate(days, 1):
        date = P.meeting_date(day)
        races = [(c, P.race_of(c)) for c in P.parse_links(_get(client, RESULTS, day), "pw01sde")]
        races = [(c, where) for c, where in races if where and where[2] == date]
        if not races:  # 中止の日は月のページに載らない。0件なら、ページが壊れている
            raise ValueError(f"{date}のレースが見つかりません（{day}）")
        for cname, (venue, number, _) in races:
            key = f"{date.replace('-', '')}_{venue}{number}R"
            if key in seen:
                continue
            seen.add(key)
            with Session() as s:
                row = s.get(PastRace, key)
                have, odds_cname = row is not None, (row.data.get("odds_cname", "") if row else "")
                need_odds = with_odds and (row is None or row.odds is None)
                need_page = row is None or (with_details and not _has_details(row.data))
                if not need_odds and not need_page:
                    continue
                saved = row.data if row else None
            log(f"{ym}（{i}/{len(days)}日目）{venue}{number}R")
            data = None
            if need_page:
                html = _get(client, RESULTS, cname)
                data = {**P.parse_past_race(html), "odds_cname": P.odds_link(html)}
                odds_cname = odds_cname or data["odds_cname"]
                # 一部が読めないだけなら None のまま残す。レース名か着順がないのは、別のページか壊れたページ
                if not data["name"] or len(data["top3"]) < 3:
                    raise ValueError(f"{date} {venue}{number}Rの結果のページを読み取れません（{cname}）")
                if with_details and not _has_details(data):
                    raise ValueError(f"{date} {venue}{number}Rの馬の番号を読み取れません（{cname}）")
                if saved is not None:
                    try:
                        data = _add_details(saved, data)
                    except ValueError as e:
                        raise ValueError(f"{date} {venue}{number}R：{e}（{cname}）") from e
            odds = None
            if need_odds and odds_cname:
                win, _ = P.parse_odds(_get(client, ODDS, odds_cname))
                if not win:
                    raise ValueError(f"{date} {venue}{number}Rのオッズのページを読み取れません（{odds_cname}）")
                odds = {str(k): v for k, v in win.items()}
            with Session.begin() as s:
                if have:
                    row = s.get(PastRace, key)
                    if data is not None:
                        row.data = data
                    if odds is not None:
                        row.odds = odds
                else:
                    s.add(
                        PastRace(
                            key=key,
                            date=date,
                            venue=venue,
                            number=number,
                            cname=cname,
                            data=data,
                            trifecta=data["trifecta"],
                            odds=odds,
                        )
                    )
            n += 1
    with Session.begin() as s:
        month = s.get(PastMonth, ym) or PastMonth(ym=ym)
        s.add(month)
        month.races = s.scalar(select(func.count()).select_from(PastRace).where(PastRace.date.like(f"{ym}-%")))
        # 片方だけを頼まれても、もう片方の「読み終えた」印は消さない
        month.odds, month.details = bool(month.odds or with_odds), bool(month.details or with_details)
        month.done, month.finished = True, datetime.now(UTC)
    return n


def queue(session: DbSession, months: list[str], with_odds: bool, with_details: bool = False) -> list[str]:
    """月ごとの仕事を足す。取り終えた月と、待っている月は足さない。"""
    active = {
        job.payload.get("month")
        for job in session.scalars(select(Job).where(Job.kind == "past", Job.status.in_(ACTIVE)))
    }
    queued = []
    for ym in months:
        if ym >= this_month() or ym in active or _finished(session.get(PastMonth, ym), with_odds, with_details):
            continue
        session.add(Job(kind="past", payload={"month": ym, "odds": with_odds, "details": with_details}))
        queued.append(ym)
    return queued


def summary(session: DbSession) -> dict:
    def count(*where) -> int:
        return session.scalar(select(func.count()).select_from(PastRace).where(*where))

    months = session.scalars(select(PastMonth).where(PastMonth.done).order_by(PastMonth.ym.desc()))
    return {
        "months": [{"ym": m.ym, "races": m.races, "odds": m.odds, "details": m.details} for m in months],
        "races": count(),
        "trifecta_100k": count(PastRace.trifecta >= 100_000),
        "trifecta_1m": count(PastRace.trifecta >= 1_000_000),
    }


def search_results(session: DbSession, where: race_search.Where, page: int, payout: int | None = None) -> dict:
    """レース結果の検索。過去の結果と、出馬表を集めたレースの結果を合わせて探す。

    payout を入れると、3連単の払戻がその金額以上のレースだけにする。払戻が分からないレースは入れない。
    """
    keys = select(PastRace.key)
    if payout:
        keys = keys.where(PastRace.trifecta >= payout)
    collected = select(RaceRow.key, ResultRow.outcome).join(ResultRow, ResultRow.race_id == RaceRow.id)
    keys = [
        *session.scalars(keys),
        *(key for key, outcome in session.execute(collected) if outcome["trifecta_payout"] >= (payout or 0)),
    ]
    found = race_search.search(keys, where, page)
    shown = found.pop("keys")
    past = {row.key: row for row in session.scalars(select(PastRace).where(PastRace.key.in_(shown)))}
    cards = {row.key: (row, result) for row, result in _cards(session, shown)}
    return {**found, "items": [_result_head(key, past.get(key), cards.get(key)) for key in shown]}


def result_detail(session: DbSession, key: str) -> dict | None:
    """1レースの結果。なければ None。読めなかった値と、集めていない値は None のまま返す。"""
    past = session.get(PastRace, key)
    card = next(iter(_cards(session, [key])), None)
    if not past and not (card and card[1]):
        return None
    race = Race(**card[0].data) if card else None
    entries = {r.umaban: r for r in race.runners} if race else {}

    def name(umaban: int | None) -> str | None:
        return entries[umaban].name if umaban in entries else None

    if past:
        cancelled, payouts = past.data.get("cancelled") or [], past.data.get("payouts") or {}
        odds = past.odds or {}
        runners = [
            {
                **{k: r.get(k) for k in ("place", "umaban", "sex", "age", "weight", "jockey", "body_weight", "pop")},
                "name": r.get("name") or name(r.get("umaban")),
                "odds": odds.get(str(r.get("umaban"))),
            }
            for r in past.data.get("runners") or []
        ]
    else:
        outcome = card[1].outcome
        cancelled, payouts = outcome["cancelled"], card[1].payouts or {}
        if not payouts and outcome["trifecta_payout"]:  # 手で入れた結果は、3連単の払戻だけを持つ
            payouts = {"3連単": {"-".join(map(str, outcome["order"])): outcome["trifecta_payout"]}}
        runners = [_top_runner(place, umaban, entries.get(umaban)) for place, umaban in enumerate(outcome["order"], 1)]
    kinds = list(P.PAY.values())  # 券種を、JRAの払戻の表と同じ順に並べる
    return {
        **_result_head(key, past, card),
        "direction": past.data.get("direction") if past else race.direction or None,
        "weight_rule": past.data.get("weight_rule") if past else race.weight_rule,
        "weather": past.data.get("weather") if past else None,
        "going": past.data.get("going") if past else None if race.going_assumed else race.going,
        "start_time": past.data.get("start_time") if past else race.start_time or None,
        "complete": bool(past),  # 全頭の着順があるか。出馬表から集めた結果は、3着まで
        "runners": runners,
        "cancelled": [{"umaban": n, "name": name(n)} for n in cancelled],
        "payouts": [
            {"type": kind, "combo": combo, "yen": yen}
            for kind in sorted(payouts, key=lambda k: kinds.index(k) if k in kinds else len(kinds))
            for combo, yen in payouts[kind].items()
        ],
    }


def _cards(session: DbSession, keys: list[str]) -> list:
    """出馬表と、その結果（なければ None）。"""
    joined = select(RaceRow, ResultRow).outerjoin(ResultRow, ResultRow.race_id == RaceRow.id)
    return list(session.execute(joined.where(RaceRow.key.in_(keys))))


def _result_head(key: str, past: PastRace | None, card) -> dict:
    """一覧の1行。過去の結果があれば、そちらを使う（全頭の着順がある）。"""
    place = race_search.place_of(key)
    if past:
        fields = ("name", "grade", "class_name", "surface", "distance", "starters")
        body = {k: past.data.get(k) for k in fields}
        body |= {"top3": past.data.get("top3") or [], "trifecta": past.trifecta}
    else:
        race, outcome = Race(**card[0].data), card[1].outcome
        body = {k: getattr(race, k) for k in ("name", "grade", "class_name", "surface", "distance")}
        out = set(outcome["cancelled"]) | {r.umaban for r in race.runners if r.cancelled}
        body |= {
            "starters": len(race.runners) - len(out),
            "top3": outcome["order"],
            "trifecta": outcome["trifecta_payout"] or None,
        }
    return {
        "key": key,
        "date": place.date,
        "venue": place.venue,
        "number": place.number,
        "race_id": card[0].id if card else None,
        **body,
    }


def _top_runner(place: int, umaban: int, entry) -> dict:
    """出馬表から集めた結果の1頭。当日の馬体重と最終の人気・オッズは集めていない。"""
    known = {k: getattr(entry, k, None) for k in ("name", "sex", "age", "weight", "jockey")}
    return {"place": str(place), "umaban": umaban, **known, "body_weight": None, "pop": None, "odds": None}
