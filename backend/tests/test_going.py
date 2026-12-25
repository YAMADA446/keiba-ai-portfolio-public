"""当日の馬場の取り直し（ADR 0030）。"""

import pages
import pytest
from app import models
from app.collector import parse as P
from app.domain import Race
from app.services import ai_queue, day_plans, jra_tasks
from helpers import mk_race, mk_run, mk_runner
from test_day import CFG, add, finish, put_odds, start, to_done, work

DATE = CFG["date"]


class Client:
    """出馬表だけを返す。読んだページの識別子を覚える。"""

    def __init__(self, baba):
        self.baba, self.seen = baba, []

    def get(self, path, cname, max_age):
        assert path == jra_tasks.CARDS  # オッズのページは読まない
        self.seen.append(cname)
        page = self.baba.get(cname, "")
        if page is None:
            raise RuntimeError("JRAのページを取得できません")
        return pages.card(baba=page)


def refresh(client):
    return jra_tasks.refresh_going(client, DATE, lambda text: None)


def store(c, n, **k):
    """JRAから集めたレースとして置く（ページの識別子つき）。"""
    race_id = add(c, n, **k)
    with models.Session.begin() as s:
        s.get(models.RaceRow, race_id).cname = f"card{n}"
    return race_id


def race_of(race_id):
    with models.Session() as s:
        return Race(**s.get(models.RaceRow, race_id).data)


def press(c, pid):
    return c.post(f"/api/plans/{pid}/going")


def scored(race_id):
    with models.Session() as s:
        rows = s.query(models.Prediction).filter_by(race_id=race_id).order_by(models.Prediction.id)
        return [(p.id, p.race_data["going"], p.scored) for p in rows]


@pytest.mark.parametrize(
    ("baba", "going", "weather"),
    [("", None, ""), ("天候 雨 ダート 重", "重", "雨"), ("天候 小雨 ダート 不良", "不良", "小雨"), ("芝 重", None, "")],
)
def test_card_reads_going_and_weather(baba, going, weather):
    card = P.parse_card(pages.card(baba=baba))
    assert (card.going, card.weather) == (going, weather)


def test_reads_one_page_for_each_track_and_updates_all_its_races(env):
    c, _ = env
    dirt = [store(c, n, start_time=f"{n + 9}時00分") for n in (1, 2, 3)]
    turf = store(c, 4, surface="芝")
    other = store(c, 5, venue="阪神")
    client = Client({"card1": "天候 雨 ダート 重", "card4": "天候 雨 芝 稍重", "card5": "天候 晴 ダート 良"})
    # 架空のカードはダートなので、芝の馬場は読めない（発表前と同じ扱い）
    assert refresh(client) == 3
    assert sorted(client.seen) == ["card1", "card4", "card5"]
    assert {(race_of(i).going, race_of(i).going_assumed, race_of(i).weather) for i in dirt} == {("重", False, "雨")}
    assert race_of(turf).going_assumed and race_of(turf).going == "良"
    assert (race_of(other).going, race_of(other).going_assumed) == ("良", False)


def test_started_races_are_left_alone(env):
    c, _ = env
    old = add(c, 1)
    with models.Session.begin() as s:
        row = s.get(models.RaceRow, old)
        row.cname, row.date = "card1", "2020-12-06"
        row.data = {**row.data, "date": "2020-12-06", "start_time": "10時00分"}
    client = Client({"card1": "ダート 重"})
    with pytest.raises(ValueError, match="すべて発走後"):
        jra_tasks.refresh_going(client, "2020-12-06", lambda text: None)
    assert client.seen == [] and race_of(old).going == "良"


def test_not_announced_changes_nothing(env):
    c, _ = env
    i = store(c, 1)
    with pytest.raises(ValueError, match="まだ発表されていません"):
        refresh(Client({}))
    assert race_of(i).going_assumed


def test_one_unreadable_track_does_not_stop_the_others(env):
    c, _ = env
    bad, good = store(c, 1), store(c, 2, venue="阪神")
    with pytest.raises(ValueError, match="中京のダート"):
        refresh(Client({"card1": None, "card2": "ダート 重"}))
    assert race_of(bad).going == "良" and race_of(good).going == "重"


def test_race_without_career_is_reported_and_left(env):
    """通算成績が取れていない馬がいると、数え直せない。そのレースだけ前のまま残し、知らせる。"""
    c, _ = env
    bad, good = store(c, 1), store(c, 2)
    with models.Session.begin() as s:
        race = mk_race([mk_runner(1, recent=[mk_run()]), mk_runner(2)], date=DATE, number=1)
        s.get(models.RaceRow, bad).data = race.model_dump()
    with pytest.raises(ValueError, match="中京1R"):
        refresh(Client({"card1": "ダート 重", "card2": "ダート 重"}))
    assert (race_of(bad).going, race_of(bad).going_assumed) == ("良", True) and race_of(good).going == "重"


def test_only_races_with_a_new_going_are_scored_again(env):
    c, _ = env
    wet, same = store(c, 1), store(c, 2, venue="阪神")
    pid = start(c)
    to_done(c, pid)
    before = {i: scored(i) for i in (wet, same)}
    assert press(c, pid).status_code == 200
    day_plans.advance()
    assert "馬場を取り直しています" in c.get(f"/api/plans/{pid}").json()["message"]
    assert work(c) == 0  # 馬場が分かるまで、採点を始めない
    refresh(Client({"card1": "天候 雨 ダート 重", "card2": "天候 晴 ダート 良"}))
    finish("going")
    plan = c.get(f"/api/plans/{pid}").json()
    assert plan["going"]["stale"] == 1
    assert {(t["venue"], t["going"], t["assumed"], t["weather"]) for t in plan["going"]["tracks"]} == {
        ("中京", "重", False, "雨"),
        ("阪神", "良", False, "晴"),
    }
    day_plans.advance()
    assert work(c) == 1  # 馬場が変わった1レースだけ。依頼文に「人気」がないことも work が見る
    day_plans.advance()
    put_odds()
    finish("odds")
    day_plans.advance()
    plan = c.get(f"/api/plans/{pid}").json()
    assert plan["stage"] == "完了" and plan["message"] == "予想が終わりました" and plan["going"]["stale"] == 0
    assert scored(same) == before[same]
    after = scored(wet)
    assert after[:1] == before[wet] and [going for _, going, _ in after] == ["良", "重"]  # 前の採点は、そのまま残る


def test_failed_rescoring_is_told(env):
    c, _ = env
    for n, venue in ((1, "中京"), (2, "阪神")):
        store(c, n, venue=venue)
    pid = start(c)
    to_done(c, pid)
    press(c, pid)
    refresh(Client({"card1": "ダート 重", "card2": "ダート 良"}))
    finish("going")
    day_plans.advance()
    job = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{job['id']}/fail", json={"error": "壊れた回答"})
    day_plans.advance()
    finish("odds")
    day_plans.advance()
    plan = c.get(f"/api/plans/{pid}").json()
    assert plan["stage"] == "完了" and "1レースは採点し直せず、前の採点のまま" in plan["message"]
    assert plan["going"]["stale"] == 1


def test_failed_refresh_goes_on_with_the_old_going(env):
    """馬場が読めなくても、予想は止めない。AIの枠も使わない。理由は画面に出す。"""
    c, _ = env
    store(c, 1)
    pid = start(c)
    to_done(c, pid)
    press(c, pid)
    finish("going", "失敗", "馬場はまだ発表されていません")
    day_plans.advance()
    assert work(c) == 0
    day_plans.advance()
    finish("odds")
    day_plans.advance()
    plan = c.get(f"/api/plans/{pid}").json()
    assert plan["stage"] == "完了" and plan["going"]["job"]["error"] == "馬場はまだ発表されていません"


def test_new_prompt_does_not_score_unchanged_races_again(env):
    c, _ = env
    store(c, 1)
    pid = start(c, rescore=True)
    to_done(c, pid)
    from helpers import PROMPT

    assert c.post("/api/prompts", json={"name": "新しい版.md", "text": PROMPT}).status_code == 200
    press(c, pid)
    refresh(Client({"card1": "ダート 良"}))
    finish("going")
    day_plans.advance()
    assert work(c) == 0


def test_refresh_is_refused(env, monkeypatch):
    c, _ = env
    store(c, 1)
    pid = start(c)
    assert press(c, 999).status_code == 404
    assert press(c, pid).status_code == 409  # 動いている間
    to_done(c, pid)
    with monkeypatch.context() as m:
        m.setattr(day_plans, "targets", lambda session, plan: [])  # 全部発走した
        assert press(c, pid).status_code == 409
        m.setattr(ai_queue, "problem", lambda provider: "休止中")
        assert press(c, pid).json()["detail"] == "休止中"
    assert c.post(f"/api/plans/{pid}/lock").status_code == 200
    assert press(c, pid).status_code == 409
    assert c.get(f"/api/plans/{pid}").json()["going"] is None  # 確定した後は、馬場の案内を出さない


@pytest.mark.parametrize(("today", "jobs"), [(DATE, 1), ("2099-12-05", 0)])
def test_plan_on_the_race_day_reads_the_going_first(env, monkeypatch, today, jobs):
    c, _ = env
    store(c, 1)
    monkeypatch.setattr(day_plans, "today", lambda: today)
    pid = start(c)
    with models.Session() as s:
        assert len(day_plans.pending(s, ["going"], DATE)) == jobs
    # 止めて再開したときは、済んだレースまで採点し直さないよう、馬場を読み直さない
    finish("going")
    c.post(f"/api/plans/{pid}/stop")
    assert c.post(f"/api/plans/{pid}/resume").status_code == 200
    with models.Session() as s:
        assert day_plans.pending(s, ["going"], DATE) == []
