"""JRAのページを組み合わせて Race を作る。"""

from datetime import date

from app.collector import parse as P
from app.collector.client import JraClient
from app.domain import Race, Record, Run, Runner
from app.scoring.engine import norm_jockey

HOUR, DAY = 3600, 86400


def count(runs: list[Run]) -> Record:
    r = Record()
    for x in runs:
        n = x.place_no
        if n == 1:
            r.first += 1
        elif n == 2:
            r.second += 1
        elif n == 3:
            r.third += 1
        else:
            r.other += 1
    return r


def apply_records(race: Race) -> None:
    """通算成績を、芝・ダートを分けて数える。馬場を変えたときも呼ぶ。"""
    for r in race.runners:
        if not r.career:
            continue
        runs = [x for x in r.career if x.started and x.surface == race.surface]
        r.going_record = count([x for x in runs if x.going == race.going])
        r.course_record = count(
            [
                x
                for x in runs
                if x.venue == race.venue and _straight(x.venue, x.surface, x.distance) == (race.direction == "直線")
            ]
        )
        r.distance_record = count([x for x in runs if x.distance == race.distance])
        r.neighbor_note = ""
        if r.distance_record.starts == 0:
            ds = sorted({x.distance for x in runs if x.distance}, key=lambda d: abs(d - race.distance))[:1]
            for d in ds:
                c = count([x for x in runs if x.distance == d])
                r.neighbor_note = f"{d}mで{fmt(c)}、今回は距離{'延長' if race.distance > d else '短縮'}"


def _straight(venue: str, surface: str, distance: int | None) -> bool:
    return venue == "新潟" and surface == "芝" and distance == 1000


def fmt(r: Record | None) -> str:
    return "未取得" if r is None else f"{r.starts}戦（{r.first}-{r.second}-{r.third}-{r.other}）"


def collect_race(client: JraClient, cname: str, log=lambda s: None) -> Race:
    card = P.parse_card(client.get("/JRADB/accessD.html", cname, 5 * 60))
    if any(e.umaban is None for e in card.entries if not e.cancelled):
        raise ValueError("馬番がまだ決まっていません（土曜分は金曜10時、日曜分は土曜10時ごろ発表）")
    notes: list[str] = []
    year = int(card.date[:4])
    jockeys: dict[str, tuple[float | None, int | None]] = {}
    results: dict[str, P.Result | None] = {}

    def jockey(c: str):
        if not c:
            return None, None
        if c not in jockeys:
            try:
                rate, link = P.parse_jockey(client.get("/JRADB/accessK.html", c, 12 * HOUR))
                wins = P.parse_graded(client.get("/JRADB/accessK.html", link, 12 * HOUR), year) if link else None
                jockeys[c] = rate, wins
            except (RuntimeError, ValueError) as e:
                notes.append(str(e))
                jockeys[c] = None, None
        return jockeys[c]

    def result(c: str):
        if not c.startswith("pw01sde"):
            return None
        if c not in results:
            try:
                results[c] = P.parse_result(client.get("/JRADB/accessS.html", c, 365 * DAY))
            except (RuntimeError, ValueError) as e:
                notes.append(str(e))
                results[c] = None
        return results[c]

    runners = []
    for i, e in enumerate(card.entries, 1):
        if e.umaban is None:
            notes.append(f"{e.name}: 取消・除外（馬番の表示なし）")
            continue
        log(f"{card.venue}{card.number}R {i}/{len(card.entries)}頭 {e.name}")
        hr: list[P.HorseRun] = []
        ok = True
        prev_c = ""
        try:
            html = client.get("/JRADB/accessU.html", e.horse, 12 * HOUR)
            hr = [x for x in P.parse_horse(html) if x.run.date < card.date]
            prev_c = _first_jockey(html, card.date)
        except (RuntimeError, ValueError) as ex:
            ok = False
            notes.append(f"{e.name}: {ex}")
        past = {x.date: x for x in e.past}
        recent, grades, complete = [], [], ok
        for n, h in enumerate(hr):
            src = past.get(h.run.date)
            if src:
                x = src.model_copy()
                x.body_weight = x.body_weight or h.run.body_weight
                x.grade = x.grade or h.run.grade
            else:
                x = h.run
                if n < 5 or x.grade or h.rated:
                    res = result(h.cname)
                    row = res.rows.get(e.name) if res else None
                    if res:
                        x.grade, x.class_name = x.grade or res.grade, res.class_name
                    if row:
                        x.umaban, x.corner4 = row["umaban"], row["corner4"]
                        # 障害レースの「上がり」は3Fではないので使わない
                        x.last3f = row["last3f"] if x.surface != "障害" else None
                        if row["seconds"] is not None and res.best is not None and x.place_no:
                            x.margin = round(row["seconds"] - res.best, 1)
                            if x.place == "1" and res.second is not None:
                                x.runner_up_gap = round(res.second - res.best, 1)
                    if x.grade and x.margin is None and x.place_no:
                        complete = False
            if n < 5:
                recent.append(x)
            if x.grade and x.margin is not None and x.margin <= 0.5 + 1e-9:
                grades.append(x)
        if not hr and e.past:
            recent = e.past[:5]
        rate, wins = jockey(e.jockey_cname)
        prev = next((x for x in recent if x.started), None)
        prev_rate = None
        if prev and norm_jockey(prev.jockey) == norm_jockey(e.jockey):
            prev_rate = rate
        elif prev:
            prev_rate = jockey(prev_c)[0]
        bw = [x.run.body_weight for x in hr if x.run.body_weight]
        runners.append(
            Runner(
                umaban=e.umaban,
                waku=e.waku,
                name=e.name,
                sex=e.sex,
                age=e.age,
                weight=e.weight,
                sire=e.sire,
                damsire=e.damsire,
                jockey=e.jockey,
                jockey_rate=rate,
                jockey_graded_wins=wins,
                trainer=e.trainer,
                prev_jockey=prev.jockey if prev else None,
                prev_jockey_rate=prev_rate,
                interval_days=(date.fromisoformat(card.date) - date.fromisoformat(prev.date)).days if prev else None,
                prev_body_weight=bw[0] if bw else None,
                prev_body_diff=bw[0] - bw[1] if len(bw) > 1 else None,
                recent=recent,
                career=[x.run for x in hr],
                grade_runs=grades,
                grade_complete=complete,
                cancelled=e.cancelled,
                # 初出走は「0戦」と分かっている。取得失敗だけ None のまま残す
                **(
                    {k: Record() for k in ("going_record", "course_record", "distance_record")} if ok and not hr else {}
                ),
            )
        )
    race = Race(
        name=card.name,
        date=card.date,
        venue=card.venue,
        number=card.number,
        meeting_no=card.meeting_no,
        meeting_day=card.meeting_day,
        surface=card.surface,
        distance=card.distance,
        direction=card.direction,
        class_name=card.class_name,
        grade=card.grade,
        weight_rule=card.weight_rule,
        going=card.going or "良",
        going_assumed=card.going is None,
        weather=card.weather,
        start_time=card.start_time,
        source_url=f"https://www.jra.go.jp/JRADB/accessD.html?CNAME={cname}",
        notes=notes,
        runners=runners,
    )
    apply_records(race)
    return race


def _first_jockey(html: str, before: str) -> str:
    for tr in P.soup(html).select("#race_unit tbody tr"):
        td = tr.find_all("td", recursive=False)
        if (
            len(td) >= 14
            and P.iso(P.txt(td[0]))
            and P.iso(P.txt(td[0])) < before
            and not any(x in P.squash(td[7]) for x in ("取消", "除外"))
        ):
            return P.cname_of(td[8].a)
    return ""
