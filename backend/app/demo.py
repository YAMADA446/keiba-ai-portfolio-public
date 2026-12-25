"""架空のデータを入れる（デモ専用）。

通信もAIも使わない。馬名・騎手名・成績・結果は、すべて架空。
"""

import random
from datetime import datetime, timedelta

from sqlalchemy import select

from app.domain import Race, Record, Run, Runner
from app.models import DayPlan, OddsRow, RaceRow, ResultRow, Session, TicketOdds
from app.scoring.engine import Judgment
from app.services import day_plans, predictions
from app.services.jra_tasks import apply_odds
from app.services.predictions import JST
from app.status import PlanStage

VENUES = ["東京", "京都"]
PREFIXES = ["アオゾラ", "ホシノ", "カゼノ", "ミライ", "ソヨカゼ", "ツキヨ", "ハルノ", "コガネ", "シロガネ", "ユウヤケ"]
SUFFIXES = ["ランナー", "ステップ", "メロディ", "コンパス", "シグナル", "ハーモニー"]
JOCKEYS = ["青空 一郎", "星野 二郎", "風間 三郎", "未来 花子", "月夜 四郎", "春野 五月"]
PROVIDERS = {"claude": 0.0, "gemini": 0.8}  # 値は、採点のばらつき
# 単勝オッズ。10万円以上を狙う買い目（ADR 0029）が出るよう、人気が割れた形にする
WIN_ODDS = [6.0, 6.5, 7.0, 8.0, 9.0, 10.0, 12.0, 14.0, 16.0, 18.0, 22.0, 28.0]
CONFIG = {
    "budget": 5000,
    "spent": 0,
    "provider": "claude",
    "style": "大穴狙い",
    "types": ["3連単"],
}


def make_run(rng: random.Random, race_date: datetime, index: int, surface: str) -> Run:
    place = rng.randint(1, 12)
    return Run(
        date=(race_date - timedelta(days=30 * (index + 1))).strftime("%Y-%m-%d"),
        venue=rng.choice(VENUES),
        surface=surface,
        distance=rng.choice([1600, 1800]),
        going="良",
        race_name="架空特別",
        class_name="2勝クラス",
        field_size=14,
        umaban=rng.randint(1, 14),
        place=str(place),
        margin=0.0 if place == 1 else round(place * 0.1, 1),
        corner4=rng.randint(1, 12),
        jockey=rng.choice(JOCKEYS),
        body_weight=480,
    )


def make_record(rng: random.Random) -> Record:
    return Record(first=rng.randint(0, 2), second=rng.randint(0, 2), third=rng.randint(0, 2), other=rng.randint(1, 5))


def make_race(rng: random.Random, race_date: datetime, venue: str, number: int) -> Race:
    surface = rng.choice(["芝", "ダート"])
    names = rng.sample([prefix + suffix for prefix in PREFIXES for suffix in SUFFIXES], 12)
    runners = []
    for index, name in enumerate(names):
        recent = [make_run(rng, race_date, i, surface) for i in range(5)]
        runners.append(
            Runner(
                umaban=index + 1,
                waku=index * 8 // 12 + 1,
                name=name,
                sex=rng.choice(["牡", "牝"]),
                age=rng.randint(3, 6),
                weight=57.0,
                sire="カクウノチチ",
                damsire="カクウノソフ",
                jockey=rng.choice(JOCKEYS),
                jockey_rate=round(rng.uniform(4, 24), 1),
                jockey_graded_wins=rng.randint(0, 4),
                prev_jockey=recent[0].jockey,
                prev_jockey_rate=round(rng.uniform(4, 24), 1),
                interval_days=30,
                prev_body_weight=480,
                prev_body_diff=rng.choice([-4, 0, 4]),
                going_record=make_record(rng),
                course_record=make_record(rng),
                distance_record=make_record(rng),
                recent=recent,
            )
        )
    return Race(
        name="架空ステークス" if number == 11 else "架空特別",
        date=race_date.strftime("%Y-%m-%d"),
        venue=venue,
        number=number,
        meeting_no=1,
        meeting_day=3,
        surface=surface,
        distance=1800,
        direction="左" if venue == "東京" else "右",
        class_name="2勝クラス",
        weight_rule="定量",
        start_time=f"{10 + number // 2}時{30 * (number % 2):02}分",
        runners=runners,
    )


def make_judgments(rng: random.Random, race: Race, noise: float) -> list[Judgment]:
    def score(ability: float) -> float:
        return round(min(9.5, max(2, ability + rng.uniform(-1, 1) * (0.5 + noise))) * 2) / 2

    judgments = []
    for runner in race.active:
        ability = 4 + (runner.jockey_rate or 0) / 6
        judgments.append(
            Judgment(
                umaban=runner.umaban,
                going=score(ability),
                course=score(ability),
                distance=score(ability),
                pedigree=score(ability),
                reason="架空の根拠（本番ではAIの理由が入る）",
            )
        )
    return judgments


def add_result(session, rng: random.Random, row: RaceRow, created: datetime) -> None:
    # どの方法にも有利にならないよう、予想とは関係なく選ぶ
    order = rng.sample([runner["umaban"] for runner in row.data["runners"]], 3)
    key = "-".join(map(str, order))
    payouts = {
        "単勝": {str(order[0]): rng.randint(20, 80) * 10},
        "馬連": {"-".join(map(str, sorted(order[:2]))): rng.randint(80, 300) * 10},
        "3連複": {"-".join(map(str, sorted(order))): rng.randint(150, 900) * 10},
        "3連単": {key: rng.randint(900, 6000) * 10},
    }
    prediction = predictions.latest(session, row.id, "claude")
    session.add(
        ResultRow(
            race_id=row.id,
            prediction_id=prediction.id,
            outcome={"order": order, "trifecta_payout": payouts["3連単"][key], "cancelled": []},
            payouts=payouts,
            note="デモ用の架空の結果",
            created=created,
        )
    )


def add_ticket_odds(session, plan: DayPlan, fetched: datetime) -> None:
    """確定した買い目の、架空のオッズ。3頭の単勝オッズから作る。"""
    for item in plan.locked["items"]:
        if item["skip"]:
            continue
        win = session.get(OddsRow, item["id"]).win
        combos = [combo for line in item["lines"] for combo in line["combos"]]
        odds = {"-".join(map(str, c)): round(win[str(c[0])] * win[str(c[1])] * win[str(c[2])] / 2, 1) for c in combos}
        session.add(
            TicketOdds(plan_id=plan.id, race_id=item["id"], odds=odds, as_of="8時00分現在オッズ", fetched=fetched)
        )


def add_day(session, rng: random.Random, race_date: datetime, finished: bool) -> None:
    rows = []
    predicted_at = race_date.replace(hour=8, tzinfo=JST)
    for venue in VENUES:
        for number in (9, 10, 11):
            race = make_race(rng, race_date, venue, number)
            row = predictions.save_race(session, race)
            rows.append(row)
            for provider, noise in PROVIDERS.items():
                judgments = make_judgments(rng, race, noise)
                prediction = predictions.save_prediction(
                    session, row.id, race, judgments, {"served_by": "デモ"}, "デモ", "demo", provider
                )
                prediction.created = predicted_at
            # ほかのデータが変わらないよう、別の乱数で並べる
            order = random.Random(race.key).sample(WIN_ODDS, len(WIN_ODDS))
            odds = {str(runner.umaban): value for runner, value in zip(race.active, order, strict=True)}
            session.add(OddsRow(race_id=row.id, win=odds, cancelled=[]))
            session.flush()
            apply_odds(session, row.id)

    plan = DayPlan(
        date=race_date.strftime("%Y-%m-%d"),
        config=CONFIG,
        stage=PlanStage.DONE,
        message="予想が終わりました（デモ用の架空データ）",
        locked=None,
    )
    session.add(plan)
    session.flush()
    if finished:
        before = race_date.replace(hour=8, tzinfo=JST)
        plan.locked = {**day_plans.compute(session, plan, before), "locked_at": before.isoformat(timespec="minutes")}
        add_ticket_odds(session, plan, before)
        for row in rows:
            add_result(session, rng, row, race_date.replace(hour=18, tzinfo=JST))


def main() -> None:
    today = datetime.now(JST).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    rng = random.Random(7)  # 毎回同じデータにする
    with Session.begin() as session:
        if session.scalar(select(RaceRow.id).limit(1)):
            return
        add_day(session, rng, today - timedelta(days=7), finished=True)
        add_day(session, rng, today + timedelta(days=1), finished=False)
    print("架空のデモデータを入れました")


if __name__ == "__main__":
    main()
