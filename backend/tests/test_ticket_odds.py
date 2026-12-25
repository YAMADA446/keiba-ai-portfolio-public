"""確定した買い目のオッズ（ADR 0028）。"""

import copy
from pathlib import Path
from typing import ClassVar

import pytest
from app import models, worker
from app.collector import parse
from app.services import day_plans, jra_tasks, ticket_odds
from app.status import JobStatus
from test_day import add, start, to_done

DATE = "2099-12-06"
LIST = "pw15orl10072026040220991206/AA"


def link(number, kind="pw158ou"):
    return f"{kind}S30720260402{number:02}20991206Z/BB"


class Fake:
    """JRAの代わり。読んだページを覚える。"""

    def __init__(self, html, numbers=(10, 11), broken=()):
        self.html, self.numbers, self.broken = html, numbers, broken
        self.read: list[str] = []

    def get(self, path, cname, age):
        assert path == jra_tasks.ODDS
        self.read.append(cname)
        if cname == jra_tasks.TOP_ODDS:
            return LIST
        if cname == LIST:
            return " ".join(link(n, kind) for n in self.numbers for kind in ("pw151ou", "pw158ou"))
        if cname in [link(n) for n in self.broken]:
            return "<p>ただいま混み合っています</p>"
        return self.html("trifecta_odds")


def locked_plan(c, numbers=(11,)):
    for n in numbers:
        add(c, n)
    pid = start(c)
    to_done(c, pid)
    assert c.post(f"/api/plans/{pid}/lock").status_code == 200
    return pid


def bought(plan):
    return {
        str(x["id"]): {"-".join(map(str, combo)) for line in x["lines"] for combo in line["combos"]}
        for x in plan["bets"]["items"]
        if not x["skip"]
    }


def test_parse_trifecta_odds(html):
    odds = parse.parse_trifecta_odds(html("trifecta_odds"))
    assert odds[(1, 2, 3)] == 123.5 and odds[(3, 2, 1)] == 321.5  # 着順で違う。赤字（100倍未満の印）も読む
    assert len(odds) == 11 * 10 * 9  # 同じ馬の組と、取り消した馬の組は入れない
    assert parse.odds_time(html("trifecta_odds")) == "12時46分現在オッズ"
    assert parse.parse_trifecta_odds(html("odds_none")) == {} and parse.odds_time(html("odds_none")) == ""


def test_large_odds_have_a_comma():
    page = """<ul class="tan3_list"><li><div class="p_line"><div class="num">1</div></div>
      <div class="p_line"><div class="num">2</div></div>
      <table><tr><th>3</th><td>12,345.6</td></tr><tr><th>4</th><td></td></tr></table></li></ul>"""
    assert parse.parse_trifecta_odds(page) == {(1, 2, 3): 12345.6}


def test_only_bought_combinations_are_kept(env, html):
    c, _ = env
    pid = locked_plan(c)
    add(c, 10)  # 確定した後に集めた、買っていないレース
    with models.Session() as s:
        before = copy.deepcopy(s.get(models.DayPlan, pid).locked)
        win = [(o.race_id, dict(o.win)) for o in s.query(models.OddsRow)]
    fake = Fake(html)
    assert ticket_odds.fetch(fake, pid, print) == 1
    assert fake.read == [jra_tasks.TOP_ODDS, LIST, link(11)]  # 買ったレースの3連単だけを開く
    plan = c.get(f"/api/plans/{pid}").json()
    (race_id, combos), *rest = bought(plan).items()
    assert not rest and combos
    row = plan["ticket_odds"]["races"][race_id]
    assert set(row["odds"]) == combos and row["as_of"] == "12時46分現在オッズ" and row["fetched"]
    for combo, value in row["odds"].items():
        a, b, third = map(int, combo.split("-"))
        assert value == (None if 12 in (a, b, third) else a * 100 + b * 10 + third + 0.5)
    with models.Session() as s:
        assert s.get(models.DayPlan, pid).locked == before  # 確定した記録は変えない
        assert [
            (o.race_id, dict(o.win)) for o in s.query(models.OddsRow)
        ] == win  # 人気の元になる単勝オッズには触れない


def test_cancelled_horse_stays_unknown(env, html):
    c, _ = env
    pid = locked_plan(c)
    with models.Session.begin() as s:
        plan = s.get(models.DayPlan, pid)
        locked = copy.deepcopy(plan.locked)
        locked["items"][0]["lines"] = [{"type": "3連単", "label": "試験", "combos": [[1, 2, 3], [1, 2, 12]]}]
        plan.locked = locked
    ticket_odds.fetch(Fake(html), pid, print)
    (row,) = c.get(f"/api/plans/{pid}").json()["ticket_odds"]["races"].values()
    assert row["odds"] == {"1-2-3": 123.5, "1-2-12": None}


def test_unreadable_page_keeps_the_last_odds(env, html):
    c, _ = env
    pid = locked_plan(c, (10, 11))
    assert ticket_odds.fetch(Fake(html), pid, print) == 2
    before = c.get(f"/api/plans/{pid}").json()["ticket_odds"]["races"]
    with pytest.raises(ValueError, match="中京11R"):  # 読めたレースは残し、読めなかったレースを知らせる
        ticket_odds.fetch(Fake(html, broken=(11,)), pid, print)
    after = c.get(f"/api/plans/{pid}").json()["ticket_odds"]["races"]
    assert {k: v["odds"] for k, v in after.items()} == {k: v["odds"] for k, v in before.items()}
    assert sum(after[k]["fetched"] != before[k]["fetched"] for k in after) == 1


def test_not_on_sale_yet(env, html):
    c, _ = env
    pid = locked_plan(c)

    class Empty:
        seen: ClassVar[list[str]] = []

        def get(self, path, cname, age):
            return html("odds_none")

    with pytest.raises(ValueError, match="一覧にありません"):
        ticket_odds.fetch(Empty(), pid, print)


def test_request_needs_a_locked_plan_and_is_not_doubled(env, html):
    c, _ = env
    add(c, 11)
    pid = start(c)
    to_done(c, pid)
    assert c.post(f"/api/plans/{pid}/odds").status_code == 409  # 確定する前は取らない
    assert c.post("/api/plans/999/odds").status_code == 404
    c.post(f"/api/plans/{pid}/lock")
    assert c.get(f"/api/plans/{pid}").json()["ticket_odds"] == {"races": {}, "job": None}
    job = c.post(f"/api/plans/{pid}/odds").json()["job"]
    assert c.post(f"/api/plans/{pid}/odds").json()["job"] == job
    assert c.get(f"/api/plans/{pid}").json()["ticket_odds"]["job"]["status"] == "待ち"
    with models.Session() as s:
        assert worker.next_job(s).id == job
    worker.run(job, Fake(html))
    assert c.get(f"/api/plans/{pid}").json()["ticket_odds"]["races"]
    with models.Session.begin() as s:
        s.get(models.Job, job).status = JobStatus.DONE
    assert c.post(f"/api/plans/{pid}/odds").json()["job"] != job  # 終わった後は、取り直せる


def test_only_win5_has_no_odds(env):
    c, _ = env
    pid = locked_plan(c)
    with models.Session.begin() as s:
        plan = s.get(models.DayPlan, pid)
        plan.locked = {**plan.locked, "items": [{**x, "skip": True} for x in plan.locked["items"]]}
    r = c.post(f"/api/plans/{pid}/odds")
    assert r.status_code == 409 and "WIN5" in r.json()["detail"]


def test_ticket_odds_are_read_only_for_the_plan_screen():
    """採点・AIへの依頼・動画の部品から、買い目のオッズを読ませない。"""
    app = Path(ticket_odds.__file__).parents[1]
    users = {
        str(path.relative_to(app))
        for path in app.rglob("*.py")
        if "TicketOdds" in path.read_text("utf-8") or "ticket_odds" in path.read_text("utf-8")
    }
    assert users == {
        "models.py",
        "demo.py",
        "worker.py",  # 仕事を動かす
        "api/days.py",  # 取得のボタン
        "services/ticket_odds.py",
        "services/day_plans.py",  # 1日の予想の画面
        "services/youtube.py",  # 待っている仕事の名前だけ
    }


def test_fetching_changes_neither_scores_nor_bets(env, html):
    c, _ = env
    pid = locked_plan(c)

    def snapshot():
        with models.Session() as s:
            rows = [
                {col.name: copy.deepcopy(getattr(p, col.name)) for col in models.Prediction.__table__.columns}
                for p in s.query(models.Prediction)
            ]
            return rows, day_plans.compute(s, s.get(models.DayPlan, pid))

    before = snapshot()
    assert before[0]
    ticket_odds.fetch(Fake(html), pid, print)
    assert snapshot() == before
