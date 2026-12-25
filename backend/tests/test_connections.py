"""AIの接続の解除（ADR 0025）。このアプリだけが使わなくなり、Mac のログインは変えない。"""

import pytest
from app import main, models
from app.services import ai_queue
from fastapi.testclient import TestClient
from helpers import up
from test_api import limited, seed


def switch(c, provider, connected):
    return c.put(f"/api/ai/providers/{provider}/connection", json={"connected": connected})


def provider(c, name="claude"):
    return next(x for x in c.get("/api/ai/status").json()["providers"] if x["id"] == name)


def jobs(kind=None):
    with models.Session() as s:
        return [j for j in s.query(models.Job).order_by(models.Job.id) if kind in (None, j.kind)]


def test_disconnect_and_connect(env):
    c, _ = env
    i, _pid = seed(c)
    assert provider(c)["connected"] and provider(c)["problem"] == ""
    assert switch(c, "claude", False).status_code == 200
    assert switch(c, "claude", False).status_code == 200  # 二度押しても同じ
    assert not provider(c)["connected"] and "解除" in provider(c)["problem"]
    assert provider(c, "chatgpt")["problem"] == ""  # ほかのAIは変わらない
    r = c.post(f"/api/races/{i}/predict")
    assert r.status_code == 409 and "解除" in r.json()["detail"]
    up(c)  # 橋渡しの「使えます」の合図では戻らない
    assert provider(c)["problem"] != ""
    # Mac のログインには触れない：ログインやログアウトの仕事を作らない
    assert jobs("login") == [] and c.post("/api/ai/claim", json={}).json() is None
    assert switch(c, "claude", True).status_code == 200
    assert provider(c)["connected"] and c.post(f"/api/races/{i}/predict").status_code == 200


def test_unknown_provider(env):
    c, _ = env
    assert switch(c, "other", False).status_code == 422


def test_login_needs_the_connection(env):
    c, _ = env
    up(c)
    switch(c, "claude", False)
    assert c.post("/api/ai/login", json={"provider": "claude"}).status_code == 409


def test_survives_a_restart(env, monkeypatch):
    c, _ = env
    switch(c, "claude", False)
    monkeypatch.setattr(ai_queue.bridge, "disconnected", set())  # APIを起動し直した状態
    with TestClient(main.app, base_url="http://localhost") as again:
        assert not provider(again)["connected"]


def test_waiting_jobs_stop_but_running_one_finishes(env):
    c, _ = env
    i, pid = seed(c)
    c.post(f"/api/races/{i}/predict")
    running = c.post("/api/ai/claim", json={}).json()["id"]
    c.post(f"/api/races/{i}/predict?provider=chatgpt")
    with models.Session.begin() as s:
        waiting = models.Job(kind="volatility", payload={"prediction_id": pid})  # provider がなければ Claude
        s.add(waiting)
    switch(c, "claude", False)
    state = {j.id: j.status for j in jobs()}
    assert state[waiting.id] == "失敗" and state[running] == "処理中"
    assert c.post("/api/ai/claim", json={}).json()["provider"] == "chatgpt"
    # つなぎ直しても、止めた仕事は勝手に始まらない
    switch(c, "claude", True)
    assert c.post("/api/ai/claim", json={}).json() is None


def test_late_job_is_not_handed_over(env):
    """解除の後に worker が足した仕事も、橋渡しに渡さない。"""
    c, _ = env
    i, _pid = seed(c)
    switch(c, "claude", False)
    with models.Session.begin() as s:
        s.add(models.Job(kind="predict", payload={"race_id": i, "provider": "claude"}))
    assert c.post("/api/ai/claim", json={}).json() is None
    assert jobs("predict")[-1].status == "失敗"


def test_retry_and_pay_need_the_connection(env):
    c, _ = env
    i, _pid = seed(c)
    job = limited(c, i)
    switch(c, "claude", False)
    assert c.post(f"/api/jobs/{job}/retry").status_code == 409
    assert c.get(f"/api/ai/{job}/offer").status_code == 409
    assert c.post(f"/api/ai/{job}/pay", json={"confirm": True, "max_usd": 1}).status_code == 409
    assert jobs("predict")[-1].status == "枠切れ"
    switch(c, "claude", True)
    assert c.post(f"/api/jobs/{job}/retry").status_code == 200


@pytest.mark.parametrize(
    ("stage", "after"), [("収集", "停止"), ("採点", "停止"), ("オッズ", "オッズ"), ("完了", "完了")]
)
def test_day_plan_stops_and_can_resume(env, stage, after):
    """採点が残る予想は止める。途中までの採点で買い目を作らない。"""
    c, _ = env
    up(c)
    with models.Session.begin() as s:
        mine = models.DayPlan(date="2099-12-06", config={"provider": "claude"}, stage=stage)
        other = models.DayPlan(date="2099-12-06", config={"provider": "chatgpt"}, stage=stage)
        s.add_all([mine, other])
    switch(c, "claude", False)
    with models.Session() as s:
        assert s.get(models.DayPlan, mine.id).stage == after
        assert s.get(models.DayPlan, other.id).stage == stage
    if after == "停止":
        assert c.post(f"/api/plans/{mine.id}/resume").status_code == 409
        switch(c, "claude", True)
        assert c.post(f"/api/plans/{mine.id}/resume").status_code == 200


def test_login_job_is_stopped_too(env):
    """ログインの仕事も渡さない。渡すと、解除したAIの公式CLIが動く。"""
    c, _ = env
    up(c)
    job = c.post("/api/ai/login", json={"provider": "claude"}).json()["job"]
    switch(c, "claude", False)
    assert jobs("login")[0].status == "失敗"
    assert c.post(f"/api/jobs/{job}/retry").status_code == 409
    assert c.post("/api/ai/claim", json={}).json() is None


def test_approved_payment_is_not_kept(env):
    """承認済みの追加請求は、解除で取り消す。つなぎ直してやり直しても、追加請求にならない。"""
    c, _ = env
    i, _pid = seed(c)
    job = limited(c, i)
    assert c.post(f"/api/ai/{job}/pay", json={"confirm": True, "max_usd": 1}).status_code == 200
    switch(c, "claude", False)
    switch(c, "claude", True)
    assert c.post("/api/ai/claim", json={}).json() is None
    assert c.post(f"/api/jobs/{job}/retry").status_code == 200
    assert "paid" not in c.post("/api/ai/claim", json={}).json()


def test_job_added_while_disconnected_does_not_start_on_connect(env):
    """解除中に足された仕事は、橋渡しが見に来る前につなぎ直しても始めない。"""
    c, _ = env
    i, _pid = seed(c)
    switch(c, "claude", False)
    with models.Session.begin() as s:
        s.add(models.Job(kind="predict", payload={"race_id": i, "provider": "claude"}))
    switch(c, "claude", True)
    assert c.post("/api/ai/claim", json={}).json() is None
