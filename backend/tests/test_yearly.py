"""1年の収支と、動画の「◯年の収支」の場面（ADR 0026）。本物のAI・VOICEVOX は呼ばない。"""

import pytest
from app import models
from app.services import script_edits, videos, yearly
from app.video import render
from app.video.cards import cards
from test_video import RESULT, SETTLED, add_result, claim_script, facts, locked_plan, script_for, silence

YEARLY = {
    "year": 2099,
    "until": "2099-12-05",
    "days": 3,
    "stake": 30000,
    "refund": 0,
    "payout": 18200,
    "profit": -11800,
    "roi": 60.7,
    "waiting": 2,
    "other": False,
}


def add_plan(date: str, stake: int, payout: int | None = 0, at: str = "09:00", skip: bool = False) -> int:
    """WIN5だけを確定した予想。payout が None なら、まだ結果がない。"""
    with models.Session.begin() as s:
        if payout is not None and not s.get(models.DayRow, date):
            s.add(models.DayRow(date=date, win5={"winners": [[1]], "payout": payout or 500}))
        win5 = {"legs": [["中山", 11]], "picks": [[1 if payout else 2]], "points": 1, "amount": stake, "skip": skip}
        locked = {"items": [], "unit": 100, "win5": win5, "total": stake}
        if at:
            locked["locked_at"] = f"{date}T{at}+09:00"
        plan = models.DayPlan(date=date, config={}, stage="完了", locked=locked)
        s.add(plan)
        s.flush()
        return plan.id


def balance(plan_id: int, with_day: bool = True) -> dict | None:
    with models.Session() as s:
        return yearly.balance(s, s.get(models.DayPlan, plan_id), with_day)


# ---- 計算


def test_adds_up_from_january_first(env):
    add_plan("2027-12-26", 9000)  # 前の年は数えない
    add_plan("2028-01-05", 1000, 5000)
    last = add_plan("2028-01-06", 2000)
    add_plan("2028-01-08", 4000)  # 後の開催日は数えない
    got = balance(last)
    assert got == {
        "year": 2028,
        "until": "2028-01-06",
        "days": 2,
        "stake": 3000,
        "refund": 0,
        "payout": 5000,
        "profit": 2000,
        "roi": 166.7,
        "waiting": 0,
        "other": False,
    }


def test_prediction_video_counts_up_to_the_day_before(env):
    first = add_plan("2028-01-05", 1000, 5000)
    second = add_plan("2028-01-06", 2000)
    assert balance(first, with_day=False) is None  # その年の最初の日は、まだ数えるものがない
    got = balance(second, with_day=False)
    assert (got["until"], got["days"], got["profit"]) == ("2028-01-05", 1, 4000)


def test_starts_in_2027(env):
    old, new = add_plan("2026-12-27", 1000), add_plan("2027-01-05", 1000)
    assert balance(old) is None
    assert balance(new)["stake"] == 1000


def test_only_the_last_locked_plan_of_a_day_counts(env):
    # 番号ではなく、確定した時刻で比べる
    late = add_plan("2028-01-05", 1000, at="10:00")
    early = add_plan("2028-01-05", 7000, at="09:00")
    unknown = add_plan("2028-01-05", 8000, at="")  # 時刻の記録がない
    with models.Session.begin() as s:
        s.add(models.DayPlan(date="2028-01-05", config={}, stage="完了", locked=None))  # 確定していない
    assert balance(late)["stake"] == 1000 and balance(late)["other"] is False
    for plan in (early, unknown):  # 動画の予想とは別の予想で数えている
        assert balance(plan)["stake"] == 1000 and balance(plan)["other"] is True


def test_waiting_and_skipped_days(env):
    add_plan("2028-01-05", 1000)
    add_plan("2028-01-06", 2000, payout=None)  # 結果待ち
    last = add_plan("2028-01-08", 3000, skip=True)  # 見送りだけの日
    got = balance(last)
    assert (got["days"], got["stake"], got["waiting"], got["until"]) == (1, 1000, 1, "2028-01-05")


def test_review_lists_years_with_the_same_numbers_as_the_video(env):
    c, _ = env
    add_plan("2026-12-27", 9000, 5000)  # 2027年より前は出さない
    assert c.get("/api/review/yearly").json() == {"start": 2027, "years": []}
    add_plan("2027-01-05", 7000, at="09:00")
    add_plan("2027-01-05", 1000, at="10:00")  # 同じ日は、最後に確定した1つ
    last = add_plan("2027-12-26", 2000, 5000)
    add_plan("2028-01-05", 4000)
    add_plan("2029-01-06", 1000, payout=None)  # 結果待ちだけの年は、まだ出さない
    years = c.get("/api/review/yearly").json()["years"]
    assert [(x["year"], x["days"], x["profit"]) for x in years] == [(2028, 1, -4000), (2027, 2, 2000)]
    assert {**years[1], "other": False} == balance(last)


# ---- 場面


def made(**k):
    return cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600, **k)


def test_year_scene_place_in_each_video():
    results = {"results": {"20991206_中山1R": RESULT}, "settled": SETTLED}
    review = {
        "accuracy": {"races": 0},
        "reflections": [],
    }
    assert [c.id for c in made(yearly=YEARLY)] == ["opening", "race1", "year", "closing"]
    assert [c.id for c in made(**results, yearly=YEARLY)][-3:] == ["summary", "year", "closing"]
    assert [c.id for c in made(**results, review=review, yearly=YEARLY)][-3:] == ["summary", "year", "closing"]
    assert "year" not in [c.id for c in made(**results)]


def test_year_scene_text():
    card = made(yearly=YEARLY)[-2]
    assert card.heading == "2099年の収支"
    assert card.lines == [
        "2099年12月5日まで（3開催日）",
        "投資：30,000円",
        "払戻：18,200円",
        "収支：-11,800円",
        "回収率：60.7%",
        "結果待ち：2件（この集計に入っていません）",
    ]
    assert card.mood == "sad" and "赤字" in card.facts and "実際に買った金額ではない" in card.facts
    other = made(yearly={**YEARLY, "other": True, "profit": 100})[-2]
    assert "この日は、後で確定した別の予想で数えています" in other.lines
    assert other.mood == "happy" and "黒字" in other.facts


# ---- 動画の流れ


def finish(c, job: dict, vid: int) -> None:
    with models.Session() as s:
        found = videos.cards_of(s, s.get(models.VideoRow, vid))
    r = c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("with_results", [False, True])
def test_video_keeps_the_balance_it_was_asked_with(env, tmp_path, monkeypatch, with_results):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    ids: list[int] = []
    pid = locked_plan(c, ids)  # 2099-12-06
    add_result(ids[0])
    add_plan("2099-12-05", 12300)
    body = {"provider": "claude", "results": with_results}
    vid = c.post(f"/api/plans/{pid}/videos", json=body).json()["id"]
    add_plan("2099-11-29", 45600)  # 頼んだ後で、前の日の記録が増えても変わらない
    job = claim_script(c)
    assert "id=year" in job["prompt"] and "2099年の収支" in job["prompt"]
    assert ("投資：12,300円" in job["prompt"]) is not with_results  # 結果入りは、この日の分も足す
    assert "人気" not in job["prompt"] and "オッズ" not in job["prompt"]
    finish(c, job, vid)
    add_plan("2099-11-28", 78900)
    with models.Session() as s:  # 台本の画面と試し見も、同じ場面
        found = script_edits.cards_of(s, s.get(models.VideoRow, vid))
        assert found[-2].lines[0].endswith("（2開催日）" if with_results else "（1開催日）")
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)


def test_video_asked_before_this_feature_can_be_made_again(env, tmp_path, monkeypatch):
    """前に頼んだ動画には写しがない。年の場面を足さず、そのまま作り直せる。"""
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    pid = locked_plan(c)
    add_plan("2099-12-05", 12300)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    with models.Session.begin() as s:
        job = s.query(models.Job).filter_by(kind="script").one()
        job.payload = {k: v for k, v in job.payload.items() if k != "yearly"}
    job = claim_script(c)
    assert "id=year" not in job["prompt"]
    finish(c, job, vid)
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)
