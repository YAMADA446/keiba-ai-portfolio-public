"""トップに出す、開催日の進み具合。"""

from datetime import datetime, timedelta

import pytest
from app import models
from app.collector import markdown
from app.services import progress
from app.services.predictions import JST
from app.services.progress import Action, Facts, build
from helpers import mk_race, mk_runner

DAY = "2099-12-06"
LAST = datetime(2099, 12, 6, 16, 25, tzinfo=JST)
MORNING = datetime(2099, 12, 6, 8, 0, tzinfo=JST)
EVENING = LAST + timedelta(minutes=15)
NEXT_DAY = datetime(2099, 12, 7, 8, 0, tzinfo=JST)
COLLECTED = dict(date=DAY, races=36, last_start=LAST)
PLANNED = dict(**COLLECTED, scored=36, odds=36, plan_id=1, stage="完了")
LOCKED = dict(**PLANNED, bought=3200)


@pytest.mark.parametrize(
    ("facts", "now", "action"),
    [
        (COLLECTED, MORNING, Action.PREDICT),
        (dict(**COLLECTED, collecting=True), MORNING, Action.WORKING),
        (dict(**COLLECTED, plan_id=1, stage="採点"), MORNING, Action.WORKING),
        (dict(**COLLECTED, plan_id=1, stage="停止"), MORNING, Action.RESUME),
        (PLANNED, MORNING, Action.LOCK),
        (LOCKED, MORNING, Action.PREVIEW),
        (dict(**LOCKED, making_video=True), MORNING, Action.WORKING),
        (dict(**LOCKED, preview_video=True), MORNING, Action.WAIT),
        # 最後の発走から15分は、結果を待つ
        (LOCKED, LAST - timedelta(minutes=1), Action.PREVIEW),
        (LOCKED, LAST, Action.WAIT),
        (LOCKED, EVENING - timedelta(minutes=1), Action.WAIT),
        (LOCKED, EVENING, Action.RESULTS),
        (dict(**LOCKED, results_job="処理中"), EVENING, Action.WORKING),
        (dict(**LOCKED, results=35, results_job="完了"), EVENING, Action.RESULTS),
        # 翌日に集め終わっていれば、中止などで結果のないレースを待ち続けない
        (dict(**LOCKED, results=35, results_job="完了"), NEXT_DAY, Action.VIDEO),
        (dict(**LOCKED, results=0, results_job="失敗"), NEXT_DAY, Action.RESULTS),
        (dict(**LOCKED, results=36), EVENING, Action.VIDEO),
        (dict(**LOCKED, results=36, preview_video=True), EVENING, Action.VIDEO),
        (dict(**LOCKED, results=36, result_video=True), EVENING, Action.REVIEW),
        # 発走後は確定できないので、確定をすすめない。動画も作れない
        (PLANNED, LAST, Action.WAIT),
        (dict(**PLANNED, results=36), EVENING, Action.REVIEW),
        (dict(date=DAY, races=36), EVENING, Action.PREDICT),  # 発走時刻が分からなければ、終わったことにしない
        (dict(date=DAY, races=1, results=1), EVENING, Action.REVIEW),
    ],
)
def test_next_action(facts, now, action):
    assert build(Facts(**facts), now)["next"] == action


def states(facts, now):
    return {x["label"]: (x["state"], x["detail"]) for x in build(Facts(**facts), now)["steps"]}


def test_steps_show_how_far_the_day_has_come():
    s = states({**PLANNED, "odds": 35, "missing": 2}, MORNING)
    assert list(s) == ["出馬表", "採点", "オッズ", "確定", "結果", "動画"]
    assert s["出馬表"] == ("一部", "36レース（集められず 2）")
    assert s["採点"] == ("完了", "36/36レース") and s["オッズ"] == ("一部", "35/36レース")
    assert s["確定"][0] == "次にすること" and s["結果"][0] == "まだ"
    s = states({**LOCKED, "results_job": "失敗", "results_error": "確定した結果がまだありません"}, EVENING)
    assert s["確定"] == ("完了", "3,200円")
    assert s["結果"] == ("次にすること", "0/36レース　前回：確定した結果がまだありません")
    assert states(PLANNED, EVENING)["確定"] == ("なし", "確定していません")


def test_only_one_step_is_next():
    for facts in (COLLECTED, PLANNED, LOCKED, {**LOCKED, "results": 36}):
        for now in (MORNING, EVENING):
            assert [x["state"] for x in build(Facts(**facts), now)["steps"]].count("次にすること") == 1 or (
                build(Facts(**facts), now)["next"] in (Action.WAIT, Action.REVIEW)
            )


def add(c, date, number=1):
    md = markdown.render(mk_race([mk_runner(i) for i in range(1, 13)], date=date, number=number))
    race_id = c.post("/api/races/import", json={"text": md}).json()["id"]
    with models.Session.begin() as s:  # 発走時刻は、手で取り込むMarkdownにはない
        row = s.get(models.RaceRow, race_id)
        row.data = {**row.data, "start_time": "16時25分"}
    return race_id


def test_day_is_chosen_automatically(env):
    c, _ = env
    assert c.get("/api/days/progress").json() is None

    def day(now):
        with models.Session() as s:
            found = progress.show(s, now)
        return found["date"], found["when"], found["next"]

    first = add(c, "2099-12-05")
    assert day(datetime(2099, 12, 1, tzinfo=JST)) == ("2099-12-05", "次の開催日", "predict")
    add(c, DAY)
    saturday = datetime(2099, 12, 5, 20, 0, tzinfo=JST)
    assert day(saturday) == ("2099-12-05", "今日", "results")
    with models.Session.begin() as s:
        outcome = {"order": [1, 2, 3], "trifecta_payout": 100, "cancelled": []}
        s.add(models.ResultRow(race_id=first, outcome=outcome))
    # 今日の分が全部終わったら、集めてある次の開催日へ移る
    assert day(saturday) == (DAY, "次の開催日", "predict")
    assert day(datetime(2099, 12, 10, tzinfo=JST)) == (DAY, "直前の開催日", "results")


def test_reading_the_progress_starts_nothing(env):
    c, _ = env
    add(c, DAY)
    body = c.get("/api/days/progress").json()
    assert (body["date"], body["next"], body["plan_id"]) == (DAY, "predict", None)
    assert c.get("/api/jobs").json() == [] and c.get("/api/plans").json() == []
