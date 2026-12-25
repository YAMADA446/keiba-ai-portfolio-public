from datetime import datetime
from typing import ClassVar

import pytest
from app import models
from app.collector import markdown
from app.scoring.highpay import LOW_CHANCE, MIN_CHANCE, NO_ODDS
from app.services import day_plans, jra_tasks
from app.services.predictions import JST
from helpers import PROMPT, answer, mk_race, mk_runner, up

CFG = dict(date="2099-12-06", budget=20000, provider="claude", style="大穴狙い", types=["3連単"])


def add(c, n, **k):
    md = markdown.render(mk_race([mk_runner(i) for i in range(1, 13)], date="2099-12-06", number=n, **k))
    return c.post("/api/races/import", json={"text": md}).json()["id"]


def work(c, ok=True, limit=False):
    n = 0
    while j := c.post("/api/ai/claim", json={}).json():
        n += 1
        if limit:
            c.post(f"/api/ai/{j['id']}/fail", json={"error": "枠", "limit": True})
        else:
            assert "人気" not in j["prompt"]
            c.post(
                f"/api/ai/{j['id']}/done",
                json={"data": answer(mk_race([mk_runner(i) for i in range(1, 13)])), "usage": {"served_by": "t"}},
            )
    return n


def finish(kind, status="完了", error=""):
    with models.Session.begin() as s:
        for j in day_plans.pending(s, [kind]):
            j.status, j.error = status, error


def start(c, **k):
    up(c)
    r = c.post("/api/plans", json={**CFG, **k})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# 12頭の架空の単勝オッズ。評価の高い1〜8番が売れておらず、10万円以上の見込みが30%を超える
WIN = {str(u): o for u, o in enumerate([14.0, 16.0, 18.0, 20.0, 22.0, 25.0, 28.0, 30.0, 5.0, 5.5, 6.0, 7.0], 1)}
AMOUNT = 1600  # 1レースの金額（16点）


def put_odds(win=WIN):
    """採点が済んだレースに、単勝オッズを入れる。"""
    with models.Session.begin() as s:
        for (race_id,) in s.query(models.Prediction.race_id).distinct():
            s.merge(models.OddsRow(race_id=race_id, win=win, cancelled=[]))


def to_done(c, pid, odds=True):
    """予想を最後まで進める。3連単はオッズがないと買わない（ADR 0029）ので、ふつうはオッズも入れる。"""
    finish("day")
    day_plans.advance()
    work(c)
    day_plans.advance()
    if odds:
        put_odds()
    finish("odds", "失敗", "オッズはまだ発表されていません")
    day_plans.advance()
    return c.get(f"/api/plans/{pid}").json()


def test_day_flow_lock_and_settle(env):
    c, _ = env
    ids = [add(c, 1), add(c, 2)]
    pid = start(c)
    day_plans.advance()
    assert c.get(f"/api/plans/{pid}").json()["stage"] == "収集"
    d = to_done(c, pid)
    assert d["stage"] == "完了" and "まだ発表" in d["message"]
    assert d["bets"]["total"] == 2 * AMOUNT
    # 予算が余っても、1点は100円のまま（前の「1点の金額を増やす」を送っても使わない）
    d = c.put(f"/api/plans/{pid}", json={**CFG, "fill": True}).json()
    assert d["bets"]["unit"] == 100 and d["bets"]["total"] == 2 * AMOUNT and d["bets"]["left"] == 20000 - 2 * AMOUNT
    assert "fill" not in d["config"]
    d = c.put(f"/api/plans/{pid}", json={**CFG, "budget": 2 * AMOUNT - 1}).json()
    assert d["bets"]["total"] == AMOUNT  # 1レースだけ買い、買い目は削らない
    c.put(f"/api/plans/{pid}", json=CFG)
    assert c.post(f"/api/plans/{pid}/lock").status_code == 200
    assert c.put(f"/api/plans/{pid}", json=CFG).status_code == 409
    # 確定済みでも、買いやすい形を付けて返す。点数は個別の買い目と同じ。記録には残さない
    items = c.get(f"/api/plans/{pid}").json()["bets"]["items"]
    for x in items:
        assert sum(t["points"] for t in x["tickets"]) == x["points"]
    with models.Session() as s:
        assert all("tickets" not in x for x in s.get(models.DayPlan, pid).locked["items"])
    with models.Session.begin() as s:
        s.add(
            models.ResultRow(
                race_id=ids[0],
                outcome={"order": [1, 2, 3], "trifecta_payout": 1, "cancelled": []},
                payouts={"3連単": {"1-2-3": 5000}},
            )
        )
    t = c.get(f"/api/plans/{pid}").json()["settlement"]
    assert (
        t["total"] == {"stake": 1600, "refund": 0, "payout": 5000, "profit": 3400, "roi": 312.5} and t["waiting"] == 1
    )
    assert t["by_type"]["3連単"]["payout"] == 5000


def test_debut_and_jump_are_scored_and_bought(env):
    """新馬戦と障害も、AIに採点させて買う。予算を超えても、新馬戦だからという理由では先に見送らない。"""
    c, _ = env
    add(c, 1)
    add(c, 4, surface="障害")
    add(c, 5, class_name="新馬")
    pid = start(c)
    d = to_done(c, pid)
    assert d["stage"] == "完了"
    items = {x["number"]: x for x in d["bets"]["items"]}
    assert all(not x["skip"] and x["lines"] for x in items.values()) and d["bets"]["total"] == 3 * AMOUNT
    d = c.put(f"/api/plans/{pid}", json={**CFG, "budget": 2 * AMOUNT}).json()
    items = {x["number"]: x for x in d["bets"]["items"]}
    # 見込みが同じなら、番号の順に買う（前は自信度の低い順に見送っていた。ADR 0029）
    assert [n for n, x in items.items() if x["skip"]] == [5]
    assert items[5]["skip_reason"] == "予算を超えるため見送り"


def test_limit_stops_everything_and_resumes(env):
    c, _ = env
    for n in (1, 2, 3):
        add(c, n)
    pid = start(c)
    finish("day")
    day_plans.advance()
    assert work(c, limit=True) == 1  # 1回で止まり、残りを試さない
    day_plans.advance()
    d = c.get(f"/api/plans/{pid}").json()
    assert d["stage"] == "停止" and "枠" in d["message"]
    assert c.post(f"/api/plans/{pid}/resume").status_code == 200
    assert to_done(c, pid)["stage"] == "完了"


def test_odds_only_after_scoring(env, html):
    c, _ = env
    i = add(c, 11)
    date = "2099-12-06"

    class Fake:
        read: ClassVar[list[str]] = []

        def get(self, path, cname, age):
            self.read.append(cname)
            if cname == jra_tasks.TOP_ODDS:
                return "pw15orl10072026040220991206/AA"
            if cname.startswith("pw15orl"):
                return "pw151ou1007202604021120991206Z/BB"
            return html("odds")

    f = Fake()
    with pytest.raises(ValueError):
        jra_tasks.fetch_odds(f, date, print)
    assert not any(x.startswith("pw151ou") for x in f.read)  # 採点前は開かない
    pid = start(c)
    (item,) = to_done(c, pid, odds=False)["bets"]["items"]
    assert item["skip_reason"] == NO_ODDS and item["chance"] is None
    before = c.get(f"/api/races/{i}").json()["prediction"]
    assert jra_tasks.fetch_odds(f, date, print) == 1
    p = c.get(f"/api/races/{i}").json()["prediction"]
    assert p["popularity"]["4"] == 1 and p["scored"] == before["scored"] and p["marks"] == before["marks"]
    d = c.put(f"/api/plans/{pid}", json=CFG).json()
    (item,) = d["bets"]["items"]
    assert item["skip_reason"] == LOW_CHANCE and 0 < item["chance"] < MIN_CHANCE  # 5頭のオッズなので、見込みは低い


def test_win5(env):
    c, _ = env
    for n in range(1, 6):
        add(c, n)
    with models.Session.begin() as s:
        s.add(
            models.DayRow(
                date="2099-12-06", win5={"legs": [["中京", n] for n in range(1, 6)], "winners": None, "payout": None}
            )
        )
    pid = start(c, types=["WIN5"])
    d = to_done(c, pid)
    w = d["bets"]["win5"]
    assert not w["skip"] and d["bets"]["total"] == w["amount"] == w["points"] * 100
    assert c.put(f"/api/plans/{pid}", json={**CFG, "types": ["WIN5"], "budget": 100}).json()["bets"]["win5"][
        "skip"
    ] == (w["points"] > 1)
    c.put(f"/api/plans/{pid}", json={**CFG, "types": ["WIN5"]})
    c.post(f"/api/plans/{pid}/lock")
    with models.Session.begin() as s:
        s.get(models.DayRow, "2099-12-06").win5 = {"legs": [], "winners": [[1]] * 5, "payout": 50000}
    t = c.get(f"/api/plans/{pid}").json()["settlement"]
    assert t["win5"]["hit"] and t["total"]["payout"] == 50000


def test_started_races_are_skipped(env):
    c, _ = env
    add(c, 1)
    pid = start(c)
    to_done(c, pid)
    with models.Session.begin() as s:
        r = s.query(models.RaceRow).one()
        r.data = {**r.data, "start_time": "10時00分"}
    with models.Session() as s:
        b = day_plans.compute(s, s.get(models.DayPlan, pid), datetime(2099, 12, 6, 10, 0, tzinfo=JST))
    assert b["items"][0]["skip_reason"] == "発走済み" and b["total"] == 0


def test_validation_and_stop(env):
    c, _ = env
    up(c)
    for bad in (
        dict(types=[]),
        dict(types=["x"]),
        dict(types=["単勝"]),  # 1日の予想は3連単とWIN5だけ
        dict(types=["3連単", "馬連"]),
        dict(style="x"),
        dict(style="手堅く"),  # 1日の予想は大穴狙いだけ
        dict(style="中穴狙い"),
        dict(budget=0),
        dict(date="2099-13-01"),
        dict(date="x"),
    ):
        assert c.post("/api/plans", json={**CFG, **bad}).status_code == 422, bad
    add(c, 1)
    pid = start(c)
    finish("day")
    day_plans.advance()
    assert c.post(f"/api/plans/{pid}/stop").status_code == 200
    assert work(c) == 0
    assert c.post(f"/api/plans/{pid}/lock").status_code == 409


def test_collect_day(env, html):
    class Fake:
        def get(self, path, cname, age):
            if cname == jra_tasks.TOP_CARDS:
                return html("meetings")
            if cname.startswith("pw01drl"):
                return html("race_list")
            return html("win5_before")

    assert jra_tasks.collect_day(Fake(), "2099-06-06", False, print) == 12
    with models.Session() as s:
        assert s.get(models.DayRow, "2099-06-06").win5["legs"][0] == ["阪神", 10]
        assert len(day_plans.pending(s, ["collect"], "2099-06-06")) == 12
    with pytest.raises(ValueError, match="一覧にありません"):
        jra_tasks.collect_day(Fake(), "2026-01-01", False, print)


def test_missing_races_are_reported(env):
    c, _ = env
    add(c, 1)
    pid = start(c)
    with models.Session.begin() as s:
        s.add(
            models.Job(
                kind="collect",
                payload={"cname": "x", "date": "2099-12-06", "label": "中京2R"},
                status="失敗",
                error="馬番がまだ",
            )
        )
    assert to_done(c, pid)["missing"] == [{"label": "中京2R", "error": "馬番がまだ"}]


def test_before_odds_buys_only_win5(env):
    """オッズの発表前は、配当を見積もれないので3連単を買わない（ADR 0029。前は基本形を買っていた）。WIN5は◎○で買う。"""
    c, _ = env
    for n in range(1, 6):
        add(c, n)
    with models.Session.begin() as s:
        s.add(
            models.DayRow(
                date="2099-12-06", win5={"legs": [["中京", n] for n in range(1, 6)], "winners": None, "payout": None}
            )
        )
    pid = start(c, style="大穴狙い", types=["3連単", "WIN5"])
    b = to_done(c, pid, odds=False)["bets"]
    assert all(x["skip"] and not x["lines"] for x in b["items"])
    assert {x["skip_reason"] for x in b["items"]} == {NO_ODDS}
    assert not b["win5"]["skip"] and b["win5"]["points"] == 2**5


def scored_jobs(c, **k):
    """予想を最後まで進め、AIに採点させたレースの数と、予想を返す。"""
    pid = start(c, **k)
    finish("day")
    day_plans.advance()
    n = work(c)
    return n, to_done(c, pid)


def test_rescore_only_races_not_scored_with_current_prompt(env):
    c, _ = env
    for n in (1, 2):
        add(c, n)
    assert scored_jobs(c)[0] == 2
    # 同じプロンプトのままなら、採点し直しを選んでも枠を使わない
    assert scored_jobs(c, rescore=True)[0] == 0
    new = c.post("/api/prompts", json={"name": "新.md", "text": PROMPT}).json()
    # 採点し直しを選ばなければ、前の採点を使う
    assert scored_jobs(c)[0] == 0
    n, plan = scored_jobs(c, rescore=True)
    assert n == 2 and plan["stage"] == "完了" and plan["config"]["rescore"] is True
    hashes = {c.get(f"/api/races/{x['id']}").json()["prediction"]["prompt_hash"] for x in plan["bets"]["items"]}
    assert hashes == {new["hash"]}


@pytest.mark.parametrize("prefix", ["pw01sde01", "pw01sde10"])  # 今週の結果と、過去の結果
def test_fetch_results(env, html, prefix):
    c, _ = env
    i = add(c, 11)

    class Fake:
        def get(self, path, cname, age):
            if cname == jra_tasks.TOP_RESULTS:
                return "pw01srl00072026040220991206/AA"
            if cname.startswith("pw01srl"):
                return f"{prefix}07202604021120991206/BB"
            return html("result")

    assert jra_tasks.fetch_results(Fake(), "2099-12-06", print) == 1
    assert c.get(f"/api/races/{i}").json()["result"]["outcome"]["order"] == [11, 8, 3]


def test_fetch_results_after_disqualification(env, html):
    """1着が後から失格になり、着順だけが繰り上がったページでも、払戻は表のとおりに残す。"""
    c, _ = env
    i = add(c, 11)
    page = html("result")
    for old, new in (("1", "失格"), ("2", "1"), ("3", "2")):
        page = page.replace(f'<td class="place">{old}</td>', f'<td class="place">{new}</td>')
    fourth = '<tr><td class="place">3</td><td class="num">4</td><td class="horse"><a href="#">モリノ</a></td></tr>'
    page = page.replace("</tbody>", fourth + "</tbody>")

    class Fake:
        def get(self, path, cname, age):
            if cname == jra_tasks.TOP_RESULTS:
                return "pw01srl00072026040220991206/AA"
            return "pw01sde0107202604021120991206/BB" if cname.startswith("pw01srl") else page

    assert jra_tasks.fetch_results(Fake(), "2099-12-06", print) == 1
    outcome = c.get(f"/api/races/{i}").json()["result"]["outcome"]
    assert outcome == {"order": [8, 3, 4], "trifecta_payout": 271010, "cancelled": [5]}


def test_results_markdown_download(env):
    c, _ = env
    i, j = add(c, 11), add(c, 12)
    with models.Session.begin() as s:
        s.add(
            models.ResultRow(
                race_id=i,
                outcome={"order": [3, 1, 2], "trifecta_payout": 5000, "cancelled": [5]},
                payouts={"単勝": {"3": 450}, "3連単": {"3-1-2": 5000}},
            )
        )
    r = c.get("/api/races/results.md", params={"date": "2099-12-06", "venue": "中京"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert "20991206_%E4%B8%AD%E4%BA%AC_" in r.headers["content-disposition"]  # 20991206_中京_
    text = r.text
    assert "## 中京11R" in text and "| 1着 | 3 |" in text and "| 単勝 | 3 | 450円 |" in text
    assert "| 3連単 | 3-1-2 | 5,000円 |" in text and "取消：5" in text
    # 結果のないレースは、推測で埋めず「未取得」と書く
    assert text.index("## 中京12R") > text.index("## 中京11R")
    assert "未取得" in text.split("## 中京12R")[1]
    assert c.get("/api/races/results.md", params={"date": "2099-12-07", "venue": "中京"}).status_code == 404
    assert j


def test_day_plan_uses_chosen_model(env):
    c, _ = env
    up(c)
    assert c.post("/api/plans", json={**CFG, "model": "gemini-4-hydrogen-high"}).status_code == 422
    add(c, 1)
    pid = start(c, model="claude-haiku-5-5")
    finish("day")
    day_plans.advance()
    assert c.post("/api/ai/claim", json={}).json()["model"] == "claude-haiku-5-5"
    # モデルを変えるときは、新しく予想する
    assert c.put(f"/api/plans/{pid}", json={**CFG, "model": "claude-sonnet-5-5"}).status_code == 422
    assert c.put(f"/api/plans/{pid}", json={**CFG, "model": "claude-haiku-5-5"}).status_code == 200


def restart(c, pid):
    up(c)
    return c.post(f"/api/plans/{pid}/restart")


def predictions_of(c):
    with models.Session() as s:
        return [(p.id, p.race_id, p.judgments) for p in s.query(models.Prediction).order_by(models.Prediction.id)]


def test_restart_scores_every_race_again_and_keeps_old_scores(env):
    c, _ = env
    for n in (1, 2):
        add(c, n)
    pid = start(c)
    to_done(c, pid)
    before = predictions_of(c)
    r = restart(c, pid)
    assert r.status_code == 200 and r.json()["id"] == pid  # 確定前なら、同じ予想をやり直す
    assert c.get(f"/api/plans/{pid}").json()["stage"] == "収集"
    assert restart(c, pid).status_code == 409  # 動いている間は、二重に始めない
    finish("day")
    day_plans.advance()
    assert work(c) == 2  # 同じプロンプトでも、全部採点し直す
    assert to_done(c, pid)["stage"] == "完了"
    after = predictions_of(c)
    assert after[:2] == before and len(after) == 4  # 前の採点は、そのまま残る
    # やり直しが終わった後の普通の予想は、新しい採点を使い、枠を使わない
    assert scored_jobs(c)[0] == 0


def test_restart_continues_from_the_rest_after_limit(env):
    """枠切れや条件の変更の後に再開しても、やり直しが済んだレースは採点しない。"""
    c, _ = env
    for n in (1, 2, 3):
        add(c, n)
    pid = start(c)
    to_done(c, pid)
    assert restart(c, pid).status_code == 200
    finish("day")
    day_plans.advance()
    job = c.post("/api/ai/claim", json={}).json()
    data = answer(mk_race([mk_runner(i) for i in range(1, 13)]))
    c.post(f"/api/ai/{job['id']}/done", json={"data": data, "usage": {"served_by": "t"}})
    assert work(c, limit=True) == 1
    day_plans.advance()
    plan = c.get(f"/api/plans/{pid}").json()
    assert plan["stage"] == "停止" and "1/3レース" in plan["message"]
    assert c.put(f"/api/plans/{pid}", json={**CFG, "budget": 5000}).status_code == 200
    up(c)
    assert c.post(f"/api/plans/{pid}/resume").status_code == 200
    finish("day")
    day_plans.advance()
    assert work(c) == 2
    assert to_done(c, pid)["stage"] == "完了"


def test_restart_tells_races_left_with_old_scores(env):
    c, _ = env
    for n in (1, 2):
        add(c, n)
    pid = start(c)
    to_done(c, pid)
    restart(c, pid)
    finish("day")
    day_plans.advance()
    job = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{job['id']}/fail", json={"error": "壊れた回答"})
    plan = to_done(c, pid)
    assert plan["stage"] == "完了" and "1レースは採点し直せず、前の採点のまま" in plan["message"]


def test_restart_of_locked_plan_makes_a_new_one(env):
    c, _ = env
    add(c, 1)
    pid = start(c)
    to_done(c, pid)
    with models.Session.begin() as s:  # 確定した形だけを作る
        s.get(models.DayPlan, pid).locked = locked = {
            **day_plans.compute(s, s.get(models.DayPlan, pid)),
            "locked_at": "2099-12-06T08:00",
        }
    new = restart(c, pid).json()["id"]
    assert new != pid
    finish("day")
    day_plans.advance()
    assert work(c) == 1
    with models.Session() as s:
        old = s.get(models.DayPlan, pid)
        assert old.locked == locked and old.stage == "完了"
        assert s.get(models.DayPlan, new).locked is None


def test_restart_is_refused(env, monkeypatch):
    c, _ = env
    add(c, 1)
    pid = start(c)
    to_done(c, pid)
    assert restart(c, 999).status_code == 404
    other = start(c)  # 同じ日・同じAIの別の予想が動いている
    assert restart(c, pid).status_code == 409
    to_done(c, other)
    monkeypatch.setattr(day_plans, "targets", lambda session, plan: [])  # 全部発走した
    assert restart(c, pid).status_code == 409


def test_restart_needs_the_ai(env, monkeypatch):
    c, _ = env
    add(c, 1)
    pid = start(c)
    to_done(c, pid)
    monkeypatch.setattr("app.services.ai_queue.problem", lambda provider: "休止中")
    assert c.post(f"/api/plans/{pid}/restart").status_code == 409
    assert c.get(f"/api/plans/{pid}").json()["stage"] == "完了"


def test_results_status(env):
    """答え合わせの画面に出す、結果の集まり具合。"""
    c, _ = env
    i = add(c, 1)
    add(c, 2)
    url = "/api/days/results?date=2099-12-06"
    assert c.get(url).json() == {"date": "2099-12-06", "today": False, "races": 2, "results": 0, "job": None}
    c.post("/api/days/results", json={"date": "2099-12-05"})  # 別の日の仕事は出さない
    assert c.get(url).json()["job"] is None
    first = c.post("/api/days/results", json={"date": "2099-12-06"}).json()["job"]
    assert c.post("/api/days/results", json={"date": "2099-12-06"}).json()["job"] == first  # 二重に頼まない
    assert c.get(url).json()["job"] == {"status": "待ち", "progress": "", "error": ""}
    finish("results", "失敗", "確定した結果がまだありません")
    with models.Session.begin() as s:
        s.add(models.ResultRow(race_id=i, outcome={"order": [1, 2, 3], "trifecta_payout": 100, "cancelled": []}))
    data = c.get(url).json()
    assert data["results"] == 1 and data["job"]["error"] == "確定した結果がまだありません"


def test_latest_race_day(env):
    """日付の欄の初期値。今日までで、いちばん新しい開催日（集めたレースから決める）。"""
    c, _ = env
    assert c.get("/api/days/latest").json() == {"date": None}
    i, j = add(c, 1), add(c, 2)
    assert c.get("/api/days/latest").json() == {"date": None}  # これからの日は選ばない
    with models.Session.begin() as s:
        s.get(models.RaceRow, i).date = "2020-01-05"
    assert c.get("/api/days/latest").json() == {"date": "2020-01-05"}
    assert c.get("/api/days/results").json()["date"] == "2020-01-05"
    today = datetime.now(JST).strftime("%Y-%m-%d")
    with models.Session.begin() as s:
        s.get(models.RaceRow, j).date = today
    assert c.get("/api/days/latest").json() == {"date": today}  # 当日も含める


def test_results_status_is_today_without_date(env):
    c, _ = env
    data = c.get("/api/days/results").json()
    assert data["today"] is True and data["date"] == datetime.now(JST).strftime("%Y-%m-%d") and data["races"] == 0
    assert c.get("/api/days/results?date=x").status_code == 422


def test_review_shows_the_locked_bets_apart_from_every_proposal(env):
    """予算で見送ったレースは、確定した買い目の成績に入れない。「全レースを買った場合」とは別に出す。"""
    c, _ = env
    ids = [add(c, 1), add(c, 2)]
    pid = start(c, budget=AMOUNT)
    to_done(c, pid)
    day = {"date": "2099-12-06"}
    assert c.get("/api/review", params=day).json()["locked"]["plans"] == []  # 確定前は数えない
    assert c.post(f"/api/plans/{pid}/lock").status_code == 200
    assert c.get("/api/review", params=day).json()["locked"]["plans"][0]["waiting"] == 1
    with models.Session.begin() as s:
        for i in ids:
            s.add(
                models.ResultRow(
                    race_id=i,
                    prediction_id=c.get(f"/api/races/{i}").json()["prediction"]["id"],
                    outcome={"order": [1, 2, 3], "trifecta_payout": 5000, "cancelled": []},
                    payouts={"3連単": {"1-2-3": 5000}},
                )
            )
    d = c.get("/api/review", params=day).json()
    assert d["proposed"]["stake"] == 2 * 2300
    assert d["locked"]["total"] == {"stake": 1600, "refund": 0, "payout": 5000, "profit": 3400, "roi": 312.5}
    (plan,) = d["locked"]["plans"]
    assert (plan["id"], plan["date"], plan["waiting"]) == (pid, "2099-12-06", 0)
    assert plan["total"] == d["locked"]["total"]
    assert c.get("/api/review").json()["locked"] == d["locked"]  # 全期間
    assert c.get("/api/review", params={"date": "2099-12-07"}).json()["locked"]["plans"] == []
    text = c.get("/api/review.md", params=day).text
    assert "- 確定した買い目：投資1,600円" in text and "- 全レースの提案：投資4,600円" in text


def test_review_rows_are_in_race_number_order(env):
    c, _ = env
    for n in (10, 2, 1):
        i = add(c, n)
        outcome = {"order": [1, 2, 3], "trifecta_payout": 1, "cancelled": []}
        with models.Session.begin() as s:
            s.add(models.ResultRow(race_id=i, outcome=outcome))
    rows = c.get("/api/review").json()["rows"]
    assert [(x["date"], x["venue"], x["number"]) for x in rows] == [("2099-12-06", "中京", n) for n in (1, 2, 10)]


def test_budget_goes_to_the_most_open_race(env):
    """予算が足りないとき、自信度ではなく、10万円以上になる見込みの高いレースを残す（ADR 0029）。"""
    c, _ = env
    solid, open_ = add(c, 1), add(c, 2)
    pid = start(c, budget=AMOUNT)
    to_done(c, pid)
    with models.Session.begin() as s:  # 1Rは、1番人気が1倍台の堅いオッズにする
        s.get(models.OddsRow, solid).win = {**WIN, "9": 1.5}
    items = {x["id"]: x for x in c.get(f"/api/plans/{pid}").json()["bets"]["items"]}
    assert items[solid]["skip_reason"] == LOW_CHANCE and items[solid]["chance"] < items[open_]["chance"]
    assert not items[open_]["skip"] and items[open_]["points"] == 16 and items[open_]["expected"][0] >= 150_000


def test_races_are_listed_in_order_of_start(env):
    """確定した買い目・動画・X の文は、会場やレース番号ではなく、発走の順に並ぶ。"""
    c, _ = env
    at = {add(c, n): when for n, when in ((1, "15時40分"), (2, ""), (3, "9時50分"), (4, "13時20分"))}
    pid = start(c)
    with models.Session.begin() as s:
        for row in s.query(models.RaceRow):
            row.data = {**row.data, "start_time": at[row.id]}
    with models.Session() as s:
        items = day_plans.compute(s, s.get(models.DayPlan, pid))["items"]
    assert [x["number"] for x in items] == [3, 4, 1, 2]  # 時刻が分からないレースは最後
