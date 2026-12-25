"""答え合わせ。提案・実際の購入・方法ごとの成績をまとめる。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.parse import PAY
from app.domain import Race
from app.models import Prediction, RaceRow, ResultRow
from app.review import shapes
from app.review.settle import Outcome, accuracy, settle, totals
from app.scoring.engine import Scored
from app.scoring.formula import score_formula
from app.services import ai_queue, predictions

METHODS = [*ai_queue.NAMES, "formula"]
PAY_ORDER = list(PAY.values())  # 券種を、JRAの払戻の表と同じ順に並べる


def outcome_of(result: ResultRow) -> Outcome:
    """答え合わせに使う結果。3連単の当たりは、集めた払戻の表から取る。

    払戻が表にない金額なら、人が手で直した結果なので、入れた着順と払戻で計算する。
    """
    outcome = Outcome(**result.outcome)
    table = (result.payouts or {}).get("3連単", {})
    if outcome.trifecta_payout in table.values():
        outcome.trifecta = table
    return outcome


def review(session: Session, date: str | None) -> dict:
    query = select(ResultRow, RaceRow).join(RaceRow, RaceRow.id == ResultRow.race_id)
    if date:
        query = query.where(RaceRow.date == date)

    rows, accuracies, entries, shaped = [], [], [], []
    # 文字の順（key）だと10Rが1Rの前に来るので、レース番号の順に並べる
    found = sorted(session.execute(query), key=lambda x: (x[1].date, x[1].data["venue"], x[1].data["number"]))
    for result, race_row in found:
        row, accuracy_row = _race_row(session, result, race_row)
        rows.append(row)
        if accuracy_row:
            accuracies.append(accuracy_row)
        entries.append(_methods(session, result, race_row))
        if shape := _shape(session, result, race_row):
            shaped.append(shape)

    used = {method for entry in entries for method in entry}
    common = [entry for entry in entries if used and used <= set(entry)]
    return {
        "rows": rows,
        "compare": compare(entries),
        "compare_common": compare(common),
        "common_races": len(common),
        "proposed": totals([row["proposed"] for row in rows if row["proposed"]]),
        "actual": totals([row["actual"] for row in rows if row["actual"]["stake"]]),
        "accuracy": accuracy(accuracies),
        "shapes": shapes.compare(shaped),
    }


def money_rows(session: Session) -> list[dict]:
    """全期間の、レースごとの提案と実際の金額。収支の推移に使う。"""
    query = select(ResultRow, RaceRow).join(RaceRow, RaceRow.id == ResultRow.race_id)
    return [_race_row(session, result, race_row)[0] for result, race_row in session.execute(query)]


def _race_row(session: Session, result: ResultRow, race_row: RaceRow) -> tuple[dict, dict | None]:
    outcome = outcome_of(result)
    row = {
        "id": race_row.id,
        "key": race_row.key,
        "date": race_row.date,
        "venue": race_row.data["venue"],
        "number": race_row.data["number"],
        "name": race_row.data["name"],
        "order": outcome.order,
        "payout100": outcome.trifecta_payout,
        "note": result.note,
        "actual": {
            "stake": result.actual_stake,
            "payout": result.actual_payout,
            "refund": result.actual_refund,
            "hit": result.actual_payout > 0,
        },
        "ranks": None,
        "proposed": None,
        "honmei": None,
    }
    prediction = session.get(Prediction, result.prediction_id) if result.prediction_id else None
    if not prediction:
        return row, None
    ranks = {x["umaban"]: x["rank"] for x in prediction.scored}
    row["ranks"] = [ranks.get(number) for number in outcome.order]
    row["honmei"] = next(number for number, rank in ranks.items() if rank == 1)
    if prediction.plan and not prediction.plan["skip"]:
        row["proposed"] = settle([tuple(t) for t in prediction.plan["tickets"]], outcome)
    return row, {"ranks": ranks, "order": outcome.order}


def _shape(session: Session, result: ResultRow, race_row: RaceRow) -> shapes.Entry | None:
    """「提案どおり買った場合」と同じ予想から、形を変えた買い目を作る。"""
    prediction = session.get(Prediction, result.prediction_id) if result.prediction_id else None
    if not prediction or not prediction.plan:
        return None
    _, scored, _ = predictions.load(prediction)
    cancelled = set(prediction.cancelled or [])
    return shapes.entry(race_row.date, scored, prediction.plan, cancelled, outcome_of(result))


def _methods(session: Session, result: ResultRow, race_row: RaceRow) -> dict[str, dict]:
    """方法ごとの成績。結果を入れた後の予想は比べない。"""
    outcome, race = outcome_of(result), Race(**race_row.data)
    entry: dict[str, dict] = {}
    for provider in ai_queue.NAMES:
        prediction = predictions.latest_before_start(session, race_row.id, race, provider, result.created)
        if not prediction or not prediction.plan:
            continue
        predicted_race, scored, _ = predictions.load(prediction)
        entry[provider] = _entry(scored, prediction.plan, outcome)
        if "formula" not in entry:
            plan = predictions.formula_plan(prediction).model_dump()
            # 計算式の買い目は今のルールで作り直す。見送るかどうかは、保存した予想に合わせて同じレースで比べる
            plan["skip"] = plan["skip"] or prediction.plan["skip"]
            entry["formula"] = _entry(score_formula(predicted_race), plan, outcome)
    return entry


def _entry(scored: list[Scored], plan: dict, outcome: Outcome) -> dict:
    settled = None if plan["skip"] else settle([tuple(t) for t in plan["tickets"]], outcome)
    return {"ranks": {x.umaban: x.rank for x in scored}, "order": outcome.order, "settled": settled}


def compare(entries: list[dict]) -> list[dict]:
    """entries: レースごとの {方法: {ranks, order, settled}}。"""
    table = []
    for method in METHODS:
        results = [entry[method] for entry in entries if method in entry]
        if not results:
            continue
        money = totals([x["settled"] for x in results if x["settled"]])
        table.append(
            {
                "id": method,
                "name": ai_queue.NAMES.get(method, "これまでの計算式"),
                **accuracy(results),
                "hits": money["hits"],
                "bought": money["races"],
                "stake": money["stake"],
                "profit": money["profit"],
                "roi": money["roi"],
            }
        )
    return table


def to_markdown(data: dict, date: str, locked: dict) -> str:
    """locked: 確定した買い目の成績（day_plans.locked_results の値）。"""
    lines = [
        f"# {date} 結果と反省",
        "",
        "| レース | 着順 | 3連単配当 | 評価順位 | 提案の収支 | 実際の収支 | 反省 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in data["rows"]:
        actual = row["actual"]
        cells = [
            f"{row['key'][9:]} {row['name']}",
            "-".join(map(str, row["order"])),
            f"{row['payout100']:,}円",
            "-".join(str(rank or "—") for rank in row["ranks"]) if row["ranks"] else "—",
            str(row["proposed"]["profit"]) if row["proposed"] else "見送り",
            f"{actual['payout'] + actual['refund'] - actual['stake']:,}",
            row["note"].replace("|", "／").replace("\n", " "),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    money = (("確定した買い目", locked["total"]), ("全レースの提案", data["proposed"]), ("実際", data["actual"]))
    for label, t in money:
        lines.append(
            f"\n- {label}：投資{t['stake']:,}円／返還{t['refund']:,}円／払戻{t['payout']:,}円"
            f"／収支{t['profit']:+,}円／回収率{t['roi']}%"
        )
    a = data["accuracy"]
    if a["races"]:
        lines.append(
            f"- ◎1着率{a['honmei_win']}%／◎3着内率{a['honmei_place']}%"
            f"／3着内の無印{a['unmarked']}%／2着が無印{a['second_unmarked']}%"
        )
    return "\n".join(lines) + "\n"


def results_markdown(session: Session, date: str, venue: str) -> str | None:
    """その日・その競馬場のレース結果。結果のないレースは「未取得」と書く。レースがなければ None。"""
    races = sorted(
        (
            (Race(**row.data), session.get(ResultRow, row.id))
            for row in session.scalars(select(RaceRow).where(RaceRow.date == date))
            if row.data["venue"] == venue
        ),
        key=lambda x: x[0].number,
    )
    if not races:
        return None
    lines = [f"# {date} {venue} レース結果", ""]
    for race, result in races:
        lines += [f"## {race.venue}{race.number}R {race.name}", ""]
        if not result:
            lines += ["結果：未取得", ""]
            continue
        names = {runner.umaban: runner.name for runner in race.runners}
        outcome = outcome_of(result)
        lines += ["| 着順 | 馬番 | 馬名 |", "|---|---|---|"]
        lines += [f"| {n}着 | {u} | {names.get(u, '未取得')} |" for n, u in enumerate(outcome.order, 1)]
        cancelled = "、".join(f"{u} {names.get(u, '')}".strip() for u in outcome.cancelled) or "なし"
        lines += ["", f"取消：{cancelled}", ""]
        if result.payouts:
            lines += ["| 券種 | 組番 | 払戻（100円あたり） |", "|---|---|---|"]
            order = {name: i for i, name in enumerate(PAY_ORDER)}
            for kind in sorted(result.payouts, key=lambda k: order.get(k, len(order))):
                lines += [f"| {kind} | {combo} | {yen:,}円 |" for combo, yen in result.payouts[kind].items()]
        else:
            # 手で入れた結果は、3連単の払戻だけを持つ
            lines += [f"3連単の払戻：{outcome.trifecta_payout:,}円（ほかの券種は未取得）"]
        lines.append("")
    return "\n".join(lines)
