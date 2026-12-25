"""出馬表とレース結果の検索。"""

import pytest
from app import models
from app.services import predictions
from helpers import mk_race, mk_runner


def past_row(date: str, venue: str, number: int, **data):
    return models.PastRace(
        key=f"{date.replace('-', '')}_{venue}{number}R",
        date=date,
        venue=venue,
        number=number,
        cname="x",
        data={
            "name": "架空の過去レース",
            "surface": "芝",
            "distance": 1600,
            "going": "良",
            "starters": 2,
            "top3": [2, 1, 3],
            "cancelled": [4],
            "payouts": {"3連単": {"2-1-3": 5000}, "単勝": {"2": 300}},
            "runners": [
                {"umaban": 2, "place": "1", "pop": 3, "sex": "牡", "age": 4, "weight": 57.0, "jockey": "架空 太郎"},
                {"umaban": 1, "place": "2", "pop": None, "sex": "牝", "age": 3, "weight": 55.0, "jockey": None},
            ],
            **data,
        },
        trifecta=5000,
        odds={"2": 7.5},
    )


@pytest.fixture
def client(env):
    runners = [mk_runner(n) for n in range(1, 5)]
    with models.Session.begin() as s:
        for date, venue, number in [
            ("2026-12-06", "中京", 11),
            ("2026-12-06", "中京", 2),
            ("2026-12-06", "阪神", 11),
            ("2026-11-29", "東京", 11),
        ]:
            predictions.save_race(s, mk_race(runners, date=date, venue=venue, number=number))
        row = s.query(models.RaceRow).filter_by(key="20261206_中京11R").one()
        s.add(
            models.ResultRow(
                race_id=row.id,
                outcome={"order": [3, 1, 2], "cancelled": [4], "trifecta_payout": 12340},
                payouts={"3連単": {"3-1-2": 12340}, "単勝": {"3": 450}},
            )
        )
        s.add_all(
            [
                past_row("2016-01-05", "中山", 10),
                past_row("2016-01-05", "中山", 9),
                past_row("2016-02-06", "東京", 11),
            ]
        )
    return env[0]


def places(found):
    return [(x["date"], x["venue"], x["number"]) for x in found["items"]]


def test_cards_are_narrowed_by_month_day_venue_and_number(client):
    everything = client.get("/api/races/search").json()
    assert places(everything) == [
        ("2026-12-06", "中京", 2),  # 新しい日から、競馬場ごとに番号順（文字の順にしない）
        ("2026-12-06", "中京", 11),
        ("2026-12-06", "阪神", 11),
        ("2026-11-29", "東京", 11),
    ]
    assert (everything["options"]["years"], everything["options"]["months"]) == ([2026], [11, 12])
    found = client.get("/api/races/search", params={"year": 2026, "month": 12, "number": 11}).json()
    assert places(found) == [("2026-12-06", "中京", 11), ("2026-12-06", "阪神", 11)]
    one = client.get("/api/races/search", params={"date": "2026-12-06", "venue": "中京", "number": 2}).json()
    assert one["total"] == 1 and places(one) == [("2026-12-06", "中京", 2)]


def test_options_follow_the_choices_above(client):
    options = client.get("/api/races/search", params={"year": 2026, "month": 12, "venue": "中京"}).json()["options"]
    assert options["months"] == [11, 12]  # 上の段は狭めない。選び直せるように
    assert options["dates"] == ["2026-12-06"]
    assert options["venues"] == ["中京", "阪神"]
    assert options["numbers"] == [2, 11]


def test_bad_conditions_are_rejected(client):
    for params in ({"year": 99}, {"month": 13}, {"date": "12月6日"}, {"number": 0}, {"page": 0}):
        assert client.get("/api/races/search", params=params).status_code == 422
        assert client.get("/api/past/results", params=params).status_code == 422


def test_pages(client):
    with models.Session.begin() as s:
        s.add_all(past_row("2015-01-05", "中山", n) for n in range(1, 61))
    first = client.get("/api/past/results", params={"year": 2015, "month": 1}).json()
    assert (first["total"], first["size"], len(first["items"])) == (60, 50, 50)
    second = client.get("/api/past/results", params={"year": 2015, "month": 1, "page": 2}).json()
    assert [x["number"] for x in second["items"]] == list(range(51, 61))
    # 行き過ぎたページは、最後のページを返す
    assert client.get("/api/past/results", params={"year": 2015, "month": 1, "page": 9}).json()["page"] == 2


def test_results_come_from_both_tables(client):
    found = client.get("/api/past/results").json()
    assert places(found) == [
        ("2026-12-06", "中京", 11),  # 結果のない出馬表は出さない
        ("2016-02-06", "東京", 11),
        ("2016-01-05", "中山", 9),
        ("2016-01-05", "中山", 10),
    ]
    assert (found["options"]["years"], found["options"]["months"]) == ([2026, 2016], [1, 2, 12])
    recent, old = found["items"][:2]
    assert (recent["top3"], recent["trifecta"], recent["name"]) == ([3, 1, 2], 12340, "試験")
    assert (old["top3"], old["trifecta"], old["starters"]) == ([2, 1, 3], 5000, 2)


def test_past_result_detail(client):
    detail = client.get("/api/past/results/20160206_東京11R").json()
    first, second = detail["runners"]
    assert (first["place"], first["umaban"], first["pop"], first["odds"]) == ("1", 2, 3, 7.5)
    # 馬名は集めていない。読めなかった値も、埋めずに None
    assert first["name"] is None and second["pop"] is None and second["jockey"] is None and second["odds"] is None
    assert detail["weather"] is None and detail["cancelled"] == [{"umaban": 4, "name": None}]
    assert detail["payouts"] == [
        {"type": "単勝", "combo": "2", "yen": 300},
        {"type": "3連単", "combo": "2-1-3", "yen": 5000},
    ]
    assert detail["race_id"] is None
    assert client.get("/api/past/results/20160206_東京12R").status_code == 404


def test_past_result_shows_collected_names(client):
    with models.Session.begin() as s:
        row = s.get(models.PastRace, "20160206_東京11R")
        row.data = {**row.data, "runners": [{**row.data["runners"][0], "name": "ソラノ"}, row.data["runners"][1]]}
    runners = client.get("/api/past/results/20160206_東京11R").json()["runners"]
    assert [r["name"] for r in runners] == ["ソラノ", None]


def test_collected_result_detail_has_names_but_only_top3(client):
    detail = client.get("/api/past/results/20261206_中京11R").json()
    assert [(r["place"], r["umaban"], r["name"]) for r in detail["runners"]] == [
        ("1", 3, "馬3"),
        ("2", 1, "馬1"),
        ("3", 2, "馬2"),
    ]
    assert detail["cancelled"] == [{"umaban": 4, "name": "馬4"}]
    assert detail["going"] is None  # 出馬表の馬場は仮の値。結果として出さない
    assert detail["race_id"] and detail["complete"] is False
    # 出馬表はあるが、結果がまだ
    assert client.get("/api/past/results/20261206_阪神11R").status_code == 404


def test_same_race_in_both_tables_is_one_row_with_names(client):
    with models.Session.begin() as s:
        s.add(past_row("2026-12-06", "中京", 11))
    found = client.get("/api/past/results", params={"year": 2026, "month": 12}).json()
    assert found["total"] == 1
    detail = client.get("/api/past/results/20261206_中京11R").json()
    assert detail["complete"] is True and detail["runners"][0]["name"] == "馬2"


def test_hand_written_result_without_payout_table(client):
    """手で入れた結果は、3連単の払戻だけを持つ。0円は「分からない」。"""
    with models.Session.begin() as s:
        row = s.query(models.RaceRow).filter_by(key="20261206_阪神11R").one()
        outcome = {"order": [1, 2, 3], "cancelled": [], "trifecta_payout": 0}
        s.add(models.ResultRow(race_id=row.id, outcome=outcome, payouts={}))
    detail = client.get("/api/past/results/20261206_阪神11R").json()
    assert detail["trifecta"] is None and detail["payouts"] == []


def test_year_and_month_work_alone(client):
    year = client.get("/api/past/results", params={"year": 2016}).json()
    assert year["total"] == 3 and year["options"]["months"] == [1, 2]
    month = client.get("/api/past/results", params={"month": 1}).json()  # どの年の1月でも
    assert month["total"] == 2 and month["options"]["years"] == [2026, 2016]


def test_results_at_or_above_the_payout(client):
    """入れた金額以上の3連単。ちょうどの金額も入る。払戻が分からないレースは入れない。"""
    with models.Session.begin() as s:
        unknown = past_row("2016-03-05", "中山", 1)
        unknown.trifecta = None
        s.add(unknown)

    def total(payout):
        return client.get("/api/past/results", params={"payout": payout}).json()["total"]

    assert [total(x) for x in (1, 5000, 5001, 12340, 12341)] == [4, 4, 1, 1, 0]
    found = client.get("/api/past/results", params={"payout": 5000, "year": 2016, "venue": "東京"}).json()
    assert places(found) == [("2016-02-06", "東京", 11)]
    assert client.get("/api/past/results", params={"payout": 0}).status_code == 422
