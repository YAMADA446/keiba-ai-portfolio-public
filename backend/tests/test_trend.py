"""収支の推移。"""

from app import models
from app.collector import markdown
from app.services.trend import cumulate
from helpers import mk_race, mk_runner


def money(stake, payout=0, refund=0, **k):
    return {"stake": stake, "payout": payout, "refund": refund, **k}


def test_days_are_added_up_in_order():
    rows = cumulate(
        [
            ("2099-12-13", money(1000, waiting=2)),
            ("2099-12-06", money(1200, 5000)),
            ("2099-12-06", money(300, refund=100)),  # 同じ日は足す
            ("2099-12-12", money(0)),  # 買っていない日は入れない
        ]
    )
    assert [(x["date"], x["profit"], x["cumulative"], x["waiting"]) for x in rows] == [
        ("2099-12-06", 3600, 3600, 0),
        ("2099-12-13", -1000, 2600, 2),
    ]
    assert cumulate([]) == []


def test_trend_matches_the_review_of_all_days(env):
    c, _ = env
    assert c.get("/api/review/trend").json() == {"locked": [], "actual": [], "proposed": []}
    for day, payout in (("2099-12-05", 0), ("2099-12-06", 9000)):
        md = markdown.render(mk_race([mk_runner(i) for i in range(1, 13)], date=day))
        race = c.post("/api/races/import", json={"text": md}).json()["id"]
        outcome = {"order": [1, 2, 3], "trifecta_payout": 9000, "cancelled": []}
        with models.Session.begin() as s:
            s.add(models.ResultRow(race_id=race, outcome=outcome, actual_stake=1000, actual_payout=payout))
    rows = c.get("/api/review/trend").json()["actual"]
    assert [(x["date"], x["profit"], x["cumulative"]) for x in rows] == [
        ("2099-12-05", -1000, -1000),
        ("2099-12-06", 8000, 7000),
    ]
    assert rows[-1]["cumulative"] == c.get("/api/review").json()["actual"]["profit"]
