from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest
from app import models
from app.collector import markdown
from app.services import ai_queue
from helpers import answer, mk_race, mk_runner, up
from sqlalchemy import update


def seed(c):
    md = markdown.render(mk_race([mk_runner(i) for i in range(1, 13)]))
    i = c.post("/api/races/import", json={"text": md}).json()["id"]
    up(c)
    assert c.post(f"/api/races/{i}/predict").status_code == 200
    job = c.post("/api/ai/claim", json={}).json()
    assert "人気" not in job["prompt"] and "オッズ" not in job["prompt"] and job["model"] == "claude-opus-5-5"
    race = mk_race([mk_runner(n) for n in range(1, 13)])
    c.post(f"/api/ai/{job['id']}/done", json={"data": answer(race), "usage": {"served_by": "test"}})
    return i, c.get(f"/api/races/{i}").json()["prediction"]["id"]


def test_full_flow(env):
    c, tmp = env
    i, pid = seed(c)
    assert (tmp / "20261206/中京/11R.md").exists()
    before = c.get(f"/api/races/{i}").json()["prediction"]
    p = c.put(f"/api/predictions/{pid}/popularity", json={"popularity": {str(u): 13 - u for u in range(1, 13)}}).json()
    assert p["scored"] == before["scored"] and p["marks"] == before["marks"]
    p = c.put(f"/api/predictions/{pid}/cancelled", json={"cancelled": [5]}).json()
    assert all(5 not in t for t in p["plan"]["tickets"])
    hit = p["plan"]["tickets"][0]
    r = c.put(
        f"/api/races/{i}/result",
        json={"outcome": {"order": hit, "trifecta_payout": 5000}, "actual_stake": 1000, "actual_payout": 5000},
    )
    assert r.status_code == 200
    d = c.get("/api/review", params={"date": "2026-12-06"}).json()
    assert d["proposed"]["payout"] == 5000 and d["actual"]["profit"] == 4000 and d["accuracy"]["honmei_win"] == 100
    assert "中京11R" in c.get("/api/review.md", params={"date": "2026-12-06"}).text


def test_race_markdown_download(env):
    c, _ = env
    md = markdown.render(mk_race([mk_runner(i) for i in range(1, 13)], name="試験/特別"))
    i = c.post("/api/races/import", json={"text": md}).json()["id"]
    r = c.get(f"/api/races/{i}.md")
    assert r.status_code == 200 and r.text == c.get(f"/api/races/{i}").json()["markdown"]
    assert r.headers["content-type"].startswith("text/markdown")
    # 日本語の名前をそのまま付け、ファイル名に使えない「/」は置き換える
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''" + quote("20261206_中京11R_試験_特別.md")
    assert c.get("/api/races/999.md").status_code == 404


def test_day_markdown_download(env):
    c, _ = env
    for venue, number in [("中京", 11), ("中京", 2), ("阪神", 1)]:
        md = markdown.render(mk_race([mk_runner(i) for i in range(1, 9)], venue=venue, number=number))
        assert c.post("/api/races/import", json={"text": md}).status_code == 200
    r = c.get("/api/races/day.md", params={"date": "2026-12-06", "venue": "中京"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''" + quote("20261206_中京_出馬表.md")
    # レース番号の順に並べ、他の競馬場は入れない
    assert r.text.index("# 中京2R") < r.text.index("# 中京11R") and "阪神" not in r.text
    assert c.get("/api/races/day.md", params={"date": "2026-12-07", "venue": "中京"}).status_code == 404


def test_frozen(env):
    c, _ = env
    _, pid = seed(c)
    with pytest.raises(ValueError, match="変更できません"), models.Session.begin() as s:
        s.get(models.Prediction, pid).scored = []


def test_judge_input_is_blind(env):
    c, _ = env
    _, pid = seed(c)
    with models.Session() as s:
        t = s.get(models.Prediction, pid).input_text
    assert "人気" not in t and "オッズ" not in t


def test_rejects(env):
    c, _ = env
    assert c.post("/api/races/import", json={"text": "# だめ"}).status_code == 422
    i, pid = seed(c)
    assert (
        c.put(f"/api/races/{i}/result", json={"outcome": {"order": [1, 1, 2], "trifecta_payout": 1}}).status_code == 422
    )
    assert c.put(f"/api/predictions/{pid}/popularity", json={"popularity": {"99": 1}}).status_code == 422
    ai_queue.bridge.last_seen = None
    assert c.post(f"/api/races/{i}/predict").status_code == 409
    assert c.post(f"/api/predictions/{pid}/explain").status_code == 409
    assert c.post("/api/ai/beat", json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_bad_answers_are_not_saved(env):
    c, _ = env
    i, pid = seed(c)
    for data in (None, {"horses": []}, {"horses": answer(mk_race([mk_runner(1)]))["horses"] * 12}):
        c.post(f"/api/races/{i}/predict")
        j = c.post("/api/ai/claim", json={}).json()
        c.post(f"/api/ai/{j['id']}/done", json={"data": data})
        assert c.get("/api/jobs").json()[0]["status"] == "失敗"
    assert c.get(f"/api/races/{i}").json()["prediction"]["id"] == pid


def test_no_double_spend_and_stale_answer(env):
    c, _ = env
    i, pid = seed(c)
    a = c.post(f"/api/races/{i}/predict").json()
    assert c.post(f"/api/races/{i}/predict").json() == a
    c.post("/api/ai/claim", json={})
    assert c.post("/api/ai/claim", json={"restart": True}).json() is None  # 止まった仕事は自動でやり直さない
    c.put(f"/api/predictions/{pid}/popularity", json={"popularity": {"1": 1}})
    j = c.post("/api/ai/claim", json={}).json()
    c.put(f"/api/predictions/{pid}/cancelled", json={"cancelled": [1]})
    v = {"level": "低", "reasons": [], "favorite_concerns": [], "longshot_scenarios": [], "policy": ""}
    c.post(f"/api/ai/{j['id']}/done", json={"data": v})
    assert c.get(f"/api/races/{i}").json()["prediction"]["volatility"] is None


def test_explain_stream(env):
    c, _ = env
    i, pid = seed(c)
    with models.Session.begin() as s:
        jid = ai_queue.enqueue(s, "explain", {"prediction_id": pid}).id
    assert c.post("/api/ai/claim", json={}).json()["id"] == jid
    c.post(f"/api/ai/{jid}/chunk", json={"text": "途中"})
    assert c.get("/api/jobs").json()[0]["progress"] == "途中"
    c.post(f"/api/ai/{jid}/done", json={"text": "途中まで"})
    assert c.get(f"/api/races/{i}").json()["prediction"]["explanation"] == "途中まで"


def test_explain_judges_volatility_first(env):
    """オッズを自動で入れた後（人気あり・波乱度なし）に説明を頼むと、波乱度を先に判定し、説明文に使う。"""
    c, _ = env
    i, pid = seed(c)
    c.post("/api/ai/claim", json={})  # 橋渡しを動いている状態にする
    with models.Session.begin() as s:
        s.get(models.Prediction, pid).popularity = {"1": 1}  # 自動の取り込み（apply_odds）と同じく、依頼は積まない
    with models.Session.begin() as s:
        explain = ai_queue.request_explanation(s, s.get(models.Prediction, pid)).id
    first = c.post("/api/ai/claim", json={}).json()
    kinds = {job["id"]: job["kind"] for job in c.get("/api/jobs").json()}
    assert kinds[first["id"]] == "volatility" and kinds[explain] == "explain"
    v = {"level": "高", "reasons": ["頭数が多い"], "favorite_concerns": [], "longshot_scenarios": [], "policy": ""}
    c.post(f"/api/ai/{first['id']}/done", json={"data": v})
    second = c.post("/api/ai/claim", json={}).json()
    assert second["id"] == explain and '"level": "高"' in second["prompt"]
    c.post(f"/api/ai/{explain}/done", json={"text": "説明"})
    assert c.get(f"/api/races/{i}").json()["prediction"]["volatility"]["level"] == "高"
    # 判定済みなら、波乱度はもう頼まない
    with models.Session.begin() as s:
        again = ai_queue.request_explanation(s, s.get(models.Prediction, pid)).id
    assert c.post("/api/ai/claim", json={}).json()["id"] == again


def test_failed_volatility_is_not_asked_again_for_the_same_popularity(env):
    """波乱度が失敗・枠切れのまま残っていれば、同じ人気では頼み直さない（1回押すたびに枠を2回使わない）。"""
    c, _ = env
    _, pid = seed(c)
    c.put(f"/api/predictions/{pid}/popularity", json={"popularity": {"1": 1}})  # 波乱度を積む
    volatility = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{volatility['id']}/fail", json={"error": "枠を使い切りました", "limit": True})
    with models.Session.begin() as s:
        explain = ai_queue.request_explanation(s, s.get(models.Prediction, pid)).id
    assert [job["kind"] for job in c.get("/api/jobs").json()].count("volatility") == 1
    assert c.post("/api/ai/claim", json={}).json()["id"] == explain  # 説明は、波乱度なしで書く
    c.post(f"/api/ai/{explain}/done", json={"text": "説明"})
    # 人気が変われば、波乱度を頼み直す
    with models.Session.begin() as s:
        s.get(models.Prediction, pid).popularity = {"1": 2}
    with models.Session.begin() as s:
        ai_queue.request_explanation(s, s.get(models.Prediction, pid))
    assert [job["kind"] for job in c.get("/api/jobs").json()].count("volatility") == 2


def test_explain_before_odds_does_not_judge_volatility(env):
    """人気がまだないときは、波乱度を判定しない（人気の割れ方を見られないため）。"""
    c, _ = env
    _, pid = seed(c)
    with models.Session.begin() as s:
        explain = ai_queue.request_explanation(s, s.get(models.Prediction, pid)).id
    assert c.post("/api/ai/claim", json={}).json()["id"] == explain


def limited(c, i, provider="claude"):
    c.post(f"/api/races/{i}/predict?provider={provider}")
    j = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{j['id']}/fail", json={"error": "枠を使い切りました", "limit": True})
    return j["id"]


def test_paid_needs_confirmation_every_time(env):
    c, _ = env
    i, _pid = seed(c)
    jid = limited(c, i)
    assert c.get("/api/jobs").json()[0]["status"] == "枠切れ"
    assert c.post("/api/ai/claim", json={}).json() is None  # 自動では追加請求しない
    o = c.get(f"/api/ai/{jid}/offer").json()
    assert 0 < o["estimate_usd"] < o["max_usd"] == 1.0
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": False, "max_usd": 1}).status_code == 422
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 5}).status_code == 422
    assert c.post("/api/ai/claim", json={}).json() is None
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 1}).status_code == 200
    j = c.post("/api/ai/claim", json={}).json()
    assert j["paid"] and j["max_usd"] == 1
    c.post(f"/api/ai/{jid}/fail", json={"error": "x", "limit": True})
    assert c.get("/api/jobs").json()[0]["status"] == "失敗"  # 1回の承認は1回だけ
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 1}).status_code == 409
    c.post(f"/api/jobs/{jid}/retry")
    assert "paid" not in c.post("/api/ai/claim", json={}).json()  # やり直しは追加請求にならない


def test_paid_refused_when_estimate_over_limit(env, monkeypatch):
    c, _ = env
    i, _pid = seed(c)
    jid = limited(c, i)
    monkeypatch.setattr(ai_queue, "estimate_usd", lambda _: 1.5)
    assert c.get(f"/api/ai/{jid}/offer").status_code == 409
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 1}).status_code == 409
    assert c.post("/api/ai/claim", json={}).json() is None


def test_paid_not_available(env):
    c, _ = env
    i, _ = seed(c)
    jid = limited(c, i, "chatgpt")
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 1}).status_code == 409
    jid = limited(c, i)
    up(c, paid_key=False)
    assert c.post(f"/api/ai/{jid}/pay", json={"confirm": True, "max_usd": 1}).status_code == 409


def test_providers_and_compare(env):
    c, _ = env
    i, _pid = seed(c)
    assert c.post(f"/api/races/{i}/predict?provider=gemini").status_code == 409
    assert c.post(f"/api/races/{i}/predict?provider=other").status_code == 422
    c.post(f"/api/races/{i}/predict?provider=chatgpt")
    j = c.post("/api/ai/claim", json={}).json()
    assert j["provider"] == "chatgpt"
    c.post(f"/api/ai/{j['id']}/done", json={"data": answer(mk_race([mk_runner(n) for n in range(1, 13)]))})
    d = c.get(f"/api/races/{i}").json()
    assert set(d["predictions"]) == {"claude", "chatgpt"} and len(d["prediction"]["formula"]) == 12
    c.put(f"/api/races/{i}/result", json={"outcome": {"order": [1, 2, 3], "trifecta_payout": 1000}})
    r = c.get("/api/review").json()
    assert [x["id"] for x in r["compare"]] == ["claude", "chatgpt", "formula"] and r["common_races"] == 1


def test_formula_follows_the_saved_skip(env):
    """見送りと決めて保存した前の予想（Ver.1.6までの新馬・障害）を、計算式だけ「買った」ことにしない。"""
    c, _ = env
    i, pid = seed(c)
    with models.Session.begin() as s:
        p = s.get(models.Prediction, pid)
        p.plan = {**p.plan, "skip": True, "skip_reason": "新馬戦は原則見送り"}
    c.put(f"/api/races/{i}/result", json={"outcome": {"order": [1, 2, 3], "trifecta_payout": 1000}})
    assert {x["id"]: x["bought"] for x in c.get("/api/review").json()["compare"]} == {"claude": 0, "formula": 0}


def test_login_job(env):
    c, _ = env
    up(c)
    assert c.post("/api/ai/login", json={"provider": "x"}).status_code == 422
    c.post("/api/ai/login", json={"provider": "chatgpt"})
    j = c.post("/api/ai/claim", json={}).json()
    assert j["login"] and j["provider"] == "chatgpt"
    c.post(f"/api/ai/{j['id']}/chunk", json={"text": '{"url":"u","code":"c"}'})
    assert "code" in c.get("/api/jobs").json()[0]["progress"]
    c.post("/api/ai/login", json={"provider": "chatgpt", "device": True})  # やり直し
    assert c.post(f"/api/ai/{j['id']}/done", json={"text": "古い"}).status_code == 409
    j = c.post("/api/ai/claim", json={}).json()
    assert j["device"]
    assert c.post(f"/api/ai/{j['id']}/cancel_login").status_code == 200
    assert c.post("/api/ai/claim", json={}).json() == {"cancel_login": j["id"]}
    c.post("/api/ai/login", json={"provider": "chatgpt"})
    j = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{j['id']}/done", json={"text": "ログインしました"})
    assert c.get("/api/jobs").json()[0]["status"] == "完了"


def test_paused_ai(env, monkeypatch):
    c, _ = env
    i, _ = seed(c)
    monkeypatch.setattr(ai_queue, "PAUSED", {"chatgpt"})
    r = c.post(f"/api/races/{i}/predict?provider=chatgpt")
    assert r.status_code == 409 and r.json()["detail"] == "休止中"
    assert c.post("/api/ai/login", json={"provider": "chatgpt"}).status_code == 409
    assert c.post(f"/api/races/{i}/predict").status_code == 200


def test_jobs_page_filters_and_pages(env):
    c, _ = env
    with models.Session.begin() as s:
        for n in range(1, 26):
            s.add(models.Job(kind="past", payload={"month": f"2016-{n:02d}"}))
        s.add(models.Job(kind="past", payload={"month": "2099-01"}, status="失敗", error="x"))
    first = c.get("/api/jobs/page", params={"size": 10}).json()
    assert first["total"] == 26 and first["page"] == 1 and len(first["items"]) == 10
    assert first["items"][0]["payload"]["month"] == "2099-01"  # 新しい順
    assert first["counts"] == {"待ち": 25, "処理中": 0, "完了": 0, "失敗": 1, "枠切れ": 0}
    last = c.get("/api/jobs/page", params={"size": 10, "page": 3}).json()
    assert len(last["items"]) == 6
    waiting = c.get("/api/jobs/page", params={"status": "待ち", "size": 10}).json()
    assert waiting["total"] == 25 and all(job["status"] == "待ち" for job in waiting["items"])
    assert c.get("/api/jobs/page", params={"status": "なし"}).status_code == 422
    assert c.get("/api/jobs/page", params={"page": 0}).status_code == 422
    assert c.get("/api/jobs/page", params={"size": 101}).status_code == 422


def test_jobs_page_has_times(env):
    c, _ = env
    old = datetime(2000, 1, 1, tzinfo=UTC)
    with models.Session.begin() as s:
        job = models.Job(kind="past", payload={"month": "2016-01"}, created=old, updated=old)
        s.add(job)
        s.flush()
        jid = job.id
    item = c.get("/api/jobs/page").json()["items"][0]
    assert item["created"].startswith("2000-01-01") and item["updated"].startswith("2000-01-01")
    with models.Session.begin() as s:  # worker と同じ書き方で、進み具合だけを書く
        s.execute(update(models.Job).where(models.Job.id == jid).values(progress="途中"))
    after = c.get("/api/jobs/page").json()["items"][0]
    assert after["created"] == item["created"] and not after["updated"].startswith("2000")


def test_model_choice(env):
    """予想のモデルを選べる。一覧にないモデルは受け付けない。波乱度と説明は、採点と同じモデルで続ける。"""
    c, _ = env
    i, _pid = seed(c)
    ms = c.get("/api/ai/models").json()
    claude = {m["id"]: m for m in ms["claude"]["models"]}
    assert claude["claude-opus-5-5"]["recommended"] and ms["claude"]["recommended"] == "claude-opus-5-5"
    assert claude["claude-opus-5-5"]["usage"]["count"] == 1  # モデルを選ばない採点は、既定の Opus として残る
    assert claude["claude-haiku-5-5"]["usage"]["count"] == 0
    assert c.post(f"/api/races/{i}/predict?model=claude-unknown").status_code == 422
    assert c.post(f"/api/races/{i}/predict?model=gemini-4-hydrogen-high").status_code == 422  # 別のAIのモデル
    assert c.post(f"/api/races/{i}/predict?model=claude-sonnet-5-5").status_code == 200
    j = c.post("/api/ai/claim", json={}).json()
    assert j["model"] == "claude-sonnet-5-5"
    race = mk_race([mk_runner(n) for n in range(1, 13)])
    use = {"served_by": "claude-sonnet-5-5", "input": 1000, "output": 200, "cache_read": 300}
    c.post(f"/api/ai/{j['id']}/done", json={"data": answer(race), "usage": use})
    p = c.get(f"/api/races/{i}").json()["prediction"]
    assert p["usage"]["requested_model"] == "claude-sonnet-5-5"
    sonnet = next(m for m in c.get("/api/ai/models").json()["claude"]["models"] if m["id"] == "claude-sonnet-5-5")
    assert sonnet["usage"] == {"count": 1, "input": 1300, "output": 200, "total": 1500}
    c.put(f"/api/predictions/{p['id']}/popularity", json={"popularity": {"1": 1}})
    assert c.post("/api/ai/claim", json={}).json()["model"] == "claude-sonnet-5-5"


def test_gemini_model_is_passed(env):
    c, _ = env
    i, _pid = seed(c)
    up(c, providers={"claude": "", "chatgpt": "", "gemini": ""})
    assert c.post(f"/api/races/{i}/predict?provider=gemini&model=claude-opus-5-5").status_code == 422
    c.post(f"/api/races/{i}/predict?provider=gemini&model=gemini-4-hydrogen-xhigh")
    assert c.post("/api/ai/claim", json={}).json()["model"] == "gemini-4-hydrogen-xhigh"
    c.post(f"/api/races/{i}/predict?provider=chatgpt")
    assert c.post("/api/ai/claim", json={}).json()["model"] is None  # ChatGPT は既定のモデル


def test_model_is_checked_again_and_not_doubled(env):
    """一覧にないモデルは使わない。同じレースを別のモデルで重ねて頼まない（枠を二重に使わない）。"""
    c, _ = env
    i, pid = seed(c)
    # 保存した採点に一覧にないモデルが残っていても、波乱度は既定のモデルで続ける
    with models.Session.begin() as s:
        s.execute(update(models.Prediction).where(models.Prediction.id == pid).values(usage={"requested_model": "x-1"}))
    c.put(f"/api/predictions/{pid}/popularity", json={"popularity": {"1": 1}})
    assert c.post("/api/ai/claim", json={}).json()["model"] == "claude-opus-5-5"
    # 待ち中の仕事のモデルが一覧から消えたら、分かる言葉で失敗にする
    with models.Session.begin() as s:
        s.add(models.Job(kind="predict", payload={"race_id": i, "provider": "claude", "model": "claude-gone"}))
    assert c.post("/api/ai/claim", json={}).json() is None
    assert "選べないモデル" in c.get("/api/jobs").json()[0]["error"]
    assert c.post(f"/api/races/{i}/predict?model=claude-sonnet-5-5").status_code == 200
    assert c.post(f"/api/races/{i}/predict?model=claude-haiku-5-5").status_code == 409
    assert c.post(f"/api/races/{i}/predict?model=claude-sonnet-5-5").status_code == 200  # 同じ頼みは同じ仕事


def test_bridge_allows_the_same_models():
    """橋渡しが許すモデルは、画面で選べるモデルと同じ。"""
    import importlib.util
    from pathlib import Path

    from app.llm import catalog

    path = Path(__file__).resolve().parents[2] / "bridge" / "ai_bridge.py"
    if not path.exists():  # Docker で backend だけを入れて動かすとき
        pytest.skip("bridge がありません")
    spec = importlib.util.spec_from_file_location("ai_bridge", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    assert {p: {m["id"] for m in ms} for p, ms in catalog.MODELS.items()} == bridge.ALLOWED_MODELS


def test_jobs_summary_counts_only_recent_stops(env):
    c, _ = env
    assert c.get("/api/jobs/summary").json() == {"active": 0, "stopped": 0}
    old = datetime.now(UTC) - timedelta(hours=25)
    with models.Session.begin() as s:
        for status in ("待ち", "処理中", "完了", "失敗", "枠切れ"):
            s.add(models.Job(kind="odds", payload={}, status=status))
        s.add(models.Job(kind="odds", payload={}, status="失敗", updated=old))
    assert c.get("/api/jobs/summary").json() == {"active": 2, "stopped": 2}


def test_race_links_to_the_races_before_and_after(env):
    """番号の順にたどる（10Rは9Rの次）。ほかの競馬場・ほかの日には移らない。"""
    c, _ = env
    ids = {}
    races = [("中京", 9), ("中京", 10), ("中京", 12), ("阪神", 11)]
    for venue, number in races:
        md = markdown.render(mk_race([mk_runner(i) for i in range(1, 9)], venue=venue, number=number))
        ids[venue, number] = c.post("/api/races/import", json={"text": md}).json()["id"]
    md = markdown.render(mk_race([mk_runner(i) for i in range(1, 9)], venue="中京", number=11, date="2026-12-07"))
    assert c.post("/api/races/import", json={"text": md}).status_code == 200

    def near(*key):
        return c.get(f"/api/races/{ids[key]}").json()["neighbors"]

    nine, twelve = {"id": ids["中京", 9], "number": 9}, {"id": ids["中京", 12], "number": 12}
    assert near("中京", 10) == {"previous": nine, "next": twelve}
    assert near("中京", 9)["previous"] is None and near("中京", 12)["next"] is None
    assert near("阪神", 11) == {"previous": None, "next": None}
