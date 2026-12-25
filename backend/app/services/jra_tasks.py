"""workerが行う、JRAからの1日分の取得。

オッズは、採点を保存したレースだけ読む（採点の前に人気を見ないため）。
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.collector import parse as P
from app.domain import Race
from app.models import DayRow, Job, OddsRow, Prediction, RaceRow, ResultRow, Session
from app.review.settle import Outcome
from app.services import ai_queue, predictions
from app.status import ACTIVE

TOP_CARDS, TOP_ODDS, TOP_RESULTS = "pw01dli00/F3", "pw15oli00/6D", "pw01sli00/AF"
CARDS, ODDS = "/JRADB/accessD.html", "/JRADB/accessO.html"
WIN5, RESULTS = "/JRADB/access5.html", "/JRADB/accessS.html"


def apply_odds(s, race_id: int) -> None:
    """採点済みの予想に人気を入れる。点数・印は変わらない。"""
    o = s.get(OddsRow, race_id)
    if not o:
        return
    pop = {str(u): p for u, p in P.popularity({int(k): v for k, v in o.win.items()}).items()}
    for provider in ai_queue.NAMES:
        p = predictions.latest(s, race_id, provider)
        if not p:
            continue
        known = {x["umaban"] for x in p.scored}
        p.popularity = {k: v for k, v in pop.items() if int(k) in known}
        p.cancelled = sorted((set(p.cancelled or []) | set(o.cancelled)) & known)
        p.volatility, p.explanation = None, ""
        predictions.replan(p)


def collect_day(client, date: str, refresh: bool, log) -> int:
    top = client.get(CARDS, TOP_CARDS, 300)
    meets = [m for m in P.parse_meetings(top) if m["date"] == date]
    if not meets:
        raise ValueError(f"{date} の出馬表は、JRAの今週の一覧にありません")
    found = []
    for m in meets:
        log(f"{m['label']}のレース一覧を確認中")
        found += P.parse_race_list(client.get(CARDS, m["cname"], 300))
    w5 = next((c for c in P.parse_links(top, "pw17hde0") if c.startswith("pw17hde01" + date.replace("-", ""))), None)
    win5 = P.parse_win5(client.get(WIN5, w5, 300)) if w5 else None
    with Session.begin() as s:
        s.merge(DayRow(date=date, win5={**win5, "cname": w5} if win5 else None))
        have = set() if refresh else set(s.scalars(select(RaceRow.cname).where(RaceRow.date == date)))
        wait = {
            j.payload.get("cname") for j in s.scalars(select(Job).where(Job.kind == "collect", Job.status.in_(ACTIVE)))
        }
        found = list({r["cname"]: r for r in found}.values())
        new = [r for r in found if r["cname"] not in have | wait]
        s.add_all(
            Job(
                kind="collect",
                payload={"cname": r["cname"], "date": date, "label": f"{P.race_of(r['cname'])[0]}{r['number']}R"},
            )
            for r in new
        )
    return len(new)


def refresh_going(client, date: str, log) -> int:
    """発表中の馬場を読み直し、発走前のレースに入れる（ADR 0030）。馬場が変わったレースの数を返す。

    馬場は競馬場ごとに1つなので、芝・ダートごとに、次に発走する1レースの出馬表だけを読む。
    出馬表のページにはオッズもあるが、parse_card は読まない（採点の前に人気を見ない）。
    """
    groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    with Session() as s:
        for row in predictions.upcoming(s, date):
            race = Race(**row.data)
            if row.cname:  # 貼り付けたレースは、読むページがない
                # 障害は、出馬表の芝の馬場を使う（parse_card と同じ）
                track = (race.venue, "ダート" if race.surface == "ダート" else "芝")
                groups.setdefault(track, []).append((row.id, row.cname))
    if not groups:
        raise ValueError("馬場を取り直せるレースがありません（出馬表がないか、すべて発走後です）")
    changed, announced, errors = 0, 0, []
    for (venue, surface), rows in groups.items():
        log(f"{venue}の{surface}の馬場を確認中")
        try:
            card = P.parse_card(client.get(CARDS, rows[0][1], 60))
        except (RuntimeError, ValueError) as error:  # 読めない競馬場があっても、ほかは続ける
            errors.append(f"{venue}の{surface}：{error}")
            continue
        if card.going is None:
            continue
        announced += 1
        with Session.begin() as s:
            for race_id, _ in rows:
                row = s.get(RaceRow, race_id)
                race = Race(**row.data)
                try:
                    predictions.set_going(s, row, card.going, announced=True, weather=card.weather)
                except ValueError as error:  # 通算成績が取れていない馬がいて、数え直せない
                    errors.append(f"{race.venue}{race.number}R：{error}")
                    continue
                changed += race.going != card.going
    if errors:
        raise ValueError("馬場を読めない所がありました（" + "／".join(errors) + "）")
    if not announced:
        raise ValueError("馬場はまだ発表されていません")
    return changed


def fetch_odds(client, date: str, log) -> int:
    meets = [c for c in P.parse_links(client.get(ODDS, TOP_ODDS, 60), "pw15orl") if P.meeting_date(c) == date]
    if not meets:
        raise ValueError("オッズはまだ発表されていません")
    n = 0
    for m in meets:
        for c in P.parse_links(client.get(ODDS, m, 60), "pw151ou"):
            where = P.race_of(c)
            if not where or where[2] != date:
                continue
            with Session() as s:
                r = s.scalar(select(RaceRow).where(RaceRow.key == f"{date.replace('-', '')}_{where[0]}{where[1]}R"))
                if not r or not s.scalar(select(Prediction.id).where(Prediction.race_id == r.id).limit(1)):
                    continue  # 採点前のレースは読まない
                rid = r.id
            log(f"{where[0]}{where[1]}Rのオッズを確認中")
            page = client.get(ODDS, c, 60)
            odds, out = P.parse_odds(page)
            if odds:
                with Session.begin() as s:
                    # 取り直したページで空になっても、前に取れた馬体重は消さない
                    previous = s.get(OddsRow, rid)
                    before = (previous.body if previous else None) or {}
                    found = P.parse_body_weights(page)
                    body = {**before, **{str(k): v for k, v in (found or {}).items()}}
                    s.merge(
                        OddsRow(
                            race_id=rid,
                            win={str(k): v for k, v in odds.items()},
                            cancelled=out,
                            body=body if found is not None or before else None,
                            fetched=datetime.now(UTC),
                        )
                    )
                    s.flush()
                    apply_odds(s, rid)
                n += 1
    if not n:
        raise ValueError("使えるオッズがありませんでした")
    return n


def fetch_results(client, date: str, log) -> int:
    meets = [c for c in P.parse_links(client.get(RESULTS, TOP_RESULTS, 120), "pw01srl") if P.meeting_date(c) == date]
    if not meets:
        raise ValueError("この日の結果はまだありません")
    n = 0
    for m in meets:
        for c in P.parse_links(client.get(RESULTS, m, 120), "pw01sde"):
            w = P.race_of(c)
            if not w or w[2] != date:
                continue
            with Session() as s:
                r = s.scalar(select(RaceRow).where(RaceRow.key == f"{date.replace('-', '')}_{w[0]}{w[1]}R"))
                rid = r.id if r else None
            if not rid:
                continue
            log(f"{w[0]}{w[1]}Rの結果を確認中")
            h = client.get(RESULTS, c, 120)
            order, out = P.parse_top3(h)
            pay = P.parse_payouts(h)
            if len(order) != 3 or "3連単" not in pay:
                continue
            with Session.begin() as s:
                row = s.get(ResultRow, rid)
                if not row:
                    race = Race(**s.get(RaceRow, rid).data)
                    p = predictions.latest_before_start(s, rid, race)
                    row = ResultRow(race_id=rid, prediction_id=p.id if p else None)
                    s.add(row)
                row.outcome = Outcome(
                    order=order, cancelled=out, trifecta_payout=P.trifecta_yen(pay, order) or 0
                ).model_dump()
                row.payouts = pay
            n += 1
    with Session() as s:
        d = s.get(DayRow, date)
        c = (d.win5 or {}).get("cname") if d else None
    if c:
        w5 = P.parse_win5(client.get(WIN5, c, 120))
        if w5:
            with Session.begin() as s:
                s.get(DayRow, date).win5 = {**w5, "cname": c}
    if not n:
        raise ValueError("確定した結果がまだありません")
    return n
