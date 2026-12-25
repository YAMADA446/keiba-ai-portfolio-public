from app import demo, models


def test_demo_data_fills_every_screen(env):
    client, _ = env
    demo.main()
    demo.main()  # 2回動かしても増えない
    races = client.get("/api/races").json()
    assert len(races) == 12 and sum(race["has_result"] for race in races) == 6
    review = client.get("/api/review").json()
    assert {row["id"] for row in review["compare"]} == {"claude", "gemini", "formula"}
    assert review["common_races"] == 6
    plans = client.get("/api/plans").json()
    assert len(plans) == 2
    finished = next(plan for plan in plans if plan["locked"])
    assert client.get(f"/api/plans/{finished['id']}").json()["settlement"]["waiting"] == 0
    with models.Session() as session:
        assert session.query(models.Job).count() == 0  # 通信やAIの仕事を作らない


def test_demo_shows_high_payout_bets_and_budget(env):
    """デモでも、買うレースと、予算を超えて見送るレースの両方が見える。"""
    client, _ = env
    demo.main()
    for plan in client.get("/api/plans").json():
        bets = client.get(f"/api/plans/{plan['id']}").json()["bets"]
        bought = [x for x in bets["items"] if not x["skip"]]
        assert len(bought) >= 3 and bets["total"] <= 5000 and all(x["expected"][0] >= 150_000 for x in bought)
        assert "予算を超えるため見送り" in {x["skip_reason"] for x in bets["items"]}
