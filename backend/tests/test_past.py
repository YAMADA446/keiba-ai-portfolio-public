"""過去のレース結果の収集（ADR 0007）。本物のJRAには接続しない。"""

import ast
import re
from pathlib import Path

import pytest
from app import models, worker
from app.collector import parse as P
from app.services import past
from app.status import JobStatus
from pages import PAST_TOP


@pytest.fixture(autouse=True)
def _future(monkeypatch):
    """架空のページは2099年。その月が「終わった月」になるように、今を2100年6月とする。"""
    monkeypatch.setattr(past, "this_month", lambda: "2100-06")


class FakeClient:
    """架空のページを返し、読んだページを数える。"""

    def __init__(self, html):
        self.html, self.read = html, []

    def get(self, path, cname, max_age, keep=True):
        self.read.append(cname)
        pages = {
            PAST_TOP: "past_search",
            "pw01skl10209911/B2": "past_month",
            "pw01srl10072099040120991105/C1": "past_day5",
            "pw01srl10072099040220991106/C2": "past_day6",
        }
        if cname in pages:
            return self.html(pages[cname])
        if cname.startswith("pw01sde"):
            return self.html("past_result")
        if cname.startswith("pw151ou"):
            return self.html("odds")
        raise RuntimeError(f"ページがありません: {cname}")


def test_parse_past_race(html):
    r = P.parse_past_race(html("past_result"))
    assert (r["name"], r["grade"], r["class_name"], r["weight_rule"]) == (
        "架空ステークス",
        "GIII",
        "オープン",
        "ハンデ",
    )
    assert (r["surface"], r["distance"], r["direction"], r["going"], r["weather"]) == (
        "ダート",
        1600,
        "左",
        "稍重",
        "曇",
    )
    assert r["date"] == "2099-11-05" and r["start_time"] == "15:10"
    assert r["top3"] == [7, 3, 11] and r["cancelled"] == [5] and r["starters"] == 4
    assert r["trifecta"] == 1_234_560 and r["payouts"]["3連単"] == {"7-3-11": 1_234_560}
    first = r["runners"][0]
    assert first == {
        "umaban": 7,
        "place": "1",
        "pop": 12,
        "sex": "牡",
        "age": 4,
        "weight": 57.0,
        "jockey": "架空 太郎",
        "body_weight": 466,
        "name": "ソラノ",
        "horse_id": "2095100007",
        "seconds": 96.1,
        "last3f": 31.5,
        "corners": {"1": 9, "4": 7},
        "trainer": "架空 ソラノ師",
    }
    assert r["runners"][2]["sex"] == "せん"
    assert P.odds_link(html("past_result")) == "pw151ou1007209904011120991105Z/F1"


def test_horse_id_is_the_same_for_both_kinds_of_links():
    """同じ馬でも、識別子の先頭と末尾はページによって違う。真ん中の10桁だけが馬の番号。"""
    assert P.horse_id("pw01dud102095100007/AB") == P.horse_id("pw01dud002095100007/CD") == "2095100007"
    assert P.horse_id("pw04kmk001234/AB") is None and P.horse_id("") is None


def test_missing_run_details_stay_none(html):
    """競走中止などで空の欄は、0や平均で埋めない（ルール5）。"""
    page = html("past_result").replace("1:36.1", "").replace("31.5", "")
    page = re.sub(r'<td class="corner">.*?</td>', '<td class="corner"></td>', page)
    first = P.parse_past_race(page)["runners"][0]
    assert first["seconds"] is None and first["last3f"] is None and first["corners"] is None


def test_unreadable_values_stay_none(html):
    """読めない値は推測で埋めない（ルール5）。"""
    r = P.parse_past_race(html("past_result_bare"))
    assert r["distance"] is None and r["surface"] is None and r["going"] is None and r["weather"] is None
    assert r["weight_rule"] is None and r["name"] is None
    assert r["runners"][3]["pop"] is None  # 人気の欄が空
    assert P.odds_link(html("past_result_bare")) == ""


def test_trifecta_comes_from_the_payout_table(html):
    """レース後の失格で着順だけが繰り上がり、払戻は元のままのページ。"""
    page = html("past_result").replace('<td class="place">1</td>', '<td class="place">失格</td>')
    page = page.replace('<td class="place">2</td>', '<td class="place">1</td>')
    page = page.replace('<td class="place">3</td>', '<td class="place">2</td>')
    page = page.replace('<td class="place">4</td>', '<td class="place">3</td>')
    r = P.parse_past_race(page)
    assert r["top3"] == [3, 11, 1] and r["trifecta"] == 1_234_560


def test_trifecta_yen():
    heat = {"3連単": {"1-3-2": 4000, "1-2-3": 3000}}
    assert P.trifecta_yen(heat, [1, 2, 3]) == 3000  # 同着で2通りあるときは、着順どおりの組番
    assert P.trifecta_yen(heat, [9, 8, 7]) == 4000  # 着順と合わなければ、表の最初
    assert P.trifecta_yen({"単勝": {"1": 200}}, [1, 2, 3]) is None  # 表になければ「未取得」のまま


def test_month_links_skip_the_search_page_itself(html):
    assert P.parse_month_links(html("past_search")) == {
        "2098-12": "pw01skl10209812/A1",
        "2099-11": "pw01skl10209911/B2",
    }


def test_past_month_is_resumable(env, html):
    client = FakeClient(html)
    assert past.collect_month(client, "2099-11", True, print) == 4  # 2日 × 2レース。ほかの月の開催日は読まない
    assert "pw01srl10072099030820991030/C3" not in client.read
    with models.Session() as s:
        rows = s.query(models.PastRace).order_by(models.PastRace.key).all()
        assert [r.key for r in rows] == ["20991105_中京1R", "20991105_中京2R", "20991106_中京1R", "20991106_中京2R"]
        assert rows[0].trifecta == 1_234_560 and rows[0].odds == {"1": 17.9, "2": 52.8, "3": 117.1, "4": 3.6, "5": 22.0}
        month = s.get(models.PastMonth, "2099-11")
        assert month.done and month.odds and month.races == 4
        # たどった月のページの識別子を覚える（自分で作らない）
        assert s.get(models.PastMonth, "2099-10").cname == "pw01skl10209910/D2"
    # 2回目は、取り終えた月を読まない
    again = FakeClient(html)
    assert past.collect_month(again, "2099-11", True, print) == 0 and again.read == []
    # オッズなしで取り終えた月を、オッズありで頼むと、レースだけ読み直さずにオッズを足す
    with models.Session.begin() as s:
        s.get(models.PastMonth, "2099-11").odds = False
        for r in s.query(models.PastRace):
            r.odds = None
    third = FakeClient(html)
    assert past.collect_month(third, "2099-11", True, print) == 4
    assert sum(c.startswith("pw151ou") for c in third.read) == 4


def test_stopped_month_continues_from_the_rest(env, html):
    with models.Session.begin() as s:
        s.add(models.PastRace(key="20991105_中京1R", date="2099-11-05", venue="中京", number=1, cname="x", data={}))
    client = FakeClient(html)
    assert past.collect_month(client, "2099-11", False, print) == 3
    assert not any(c.startswith("pw151ou") for c in client.read)


def test_unfinished_month_is_refused_without_api(env, html, monkeypatch):
    """今月以降は、APIを通らずに頼まれても読まない（今週のレースのオッズを読まない）。"""
    monkeypatch.setattr(past, "this_month", lambda: "2099-11")
    client = FakeClient(html)
    with pytest.raises(ValueError, match="終わっていない月"):
        past.collect_month(client, "2099-11", True, print)
    assert client.read == []
    with models.Session.begin() as s:
        assert past.queue(s, ["2099-11", "2099-10"], True) == ["2099-10"]


def test_unknown_month_is_an_error(env, html):
    with pytest.raises(ValueError, match="見つかりません"):
        past.collect_month(FakeClient(html), "2100-01", False, print)


def test_past_jobs_wait_for_other_jobs(env):
    with models.Session.begin() as s:
        s.add(models.Job(kind="past", payload={"month": "2099-11"}))
        s.add(models.Job(kind="results", payload={"date": "2099-12-06"}))
    with models.Session() as s:
        assert worker.next_job(s).kind == "results"
    with models.Session.begin() as s:
        s.query(models.Job).filter_by(kind="results").update({"status": JobStatus.DONE})
    with models.Session() as s:
        assert worker.next_job(s).kind == "past"


def test_api_queues_months_newest_first(env, monkeypatch):
    c, _ = env
    monkeypatch.setattr(past, "this_month", lambda: "2026-12")
    assert c.post("/api/past", json={"start": "2026-12", "end": "2026-12"}).status_code == 422  # 終わっていない月
    assert c.post("/api/past", json={"start": "2026-11", "end": "2026-09"}).status_code == 422  # 順番が逆
    with models.Session.begin() as s:
        s.add(models.PastMonth(ym="2026-10", done=True, odds=True, races=10))
    r = c.post("/api/past", json={"start": "2026-09", "end": "2026-11", "odds": True})
    assert r.json() == {"queued": ["2026-11", "2026-09"]}
    # 同じ月を2回頼んでも、仕事は増えない
    assert c.post("/api/past", json={"start": "2026-09", "end": "2026-11"}).json() == {"queued": []}
    summary = c.get("/api/past").json()
    assert summary["months"][0]["ym"] == "2026-10" and summary["races"] == 0


def forget_details():
    """走りの中身を集める前の形に戻す。"""
    with models.Session.begin() as s:
        s.get(models.PastMonth, "2099-11").details = False
        for r in s.query(models.PastRace):
            runners = [{k: v for k, v in x.items() if k not in P.RUN_DETAILS} for x in r.data["runners"]]
            r.data = {**r.data, "runners": runners}


def test_details_are_added_to_saved_races(env, html):
    """前に集めたレースには、足りない項目だけを足す。オッズと、前からある値は変えない。"""
    past.collect_month(FakeClient(html), "2099-11", True, print)
    forget_details()
    with models.Session.begin() as s:
        first = s.get(models.PastRace, "20991105_中京1R")
        first.data = {**first.data, "going": "前に保存した値"}
    client = FakeClient(html)
    assert past.collect_month(client, "2099-11", False, print, True) == 4
    assert not any(c.startswith("pw151ou") for c in client.read)  # オッズは読み直さない
    with models.Session() as s:
        row = s.get(models.PastRace, "20991105_中京1R")
        assert row.data["runners"][0]["horse_id"] == "2095100007" and row.data["runners"][0]["pop"] == 12
        assert row.data["going"] == "前に保存した値" and row.odds["1"] == 17.9
        month = s.get(models.PastMonth, "2099-11")
        assert month.done and month.odds and month.details
    again = FakeClient(html)
    assert past.collect_month(again, "2099-11", False, print, True) == 0 and again.read == []


def test_details_continue_from_the_rest(env, html):
    """途中で止まっても、足し終えたレースは読み直さない。"""
    past.collect_month(FakeClient(html), "2099-11", True, print)
    forget_details()
    with pytest.raises(ValueError, match="結果のページを読み取れません"):
        past.collect_month(BrokenClient(html, "pw01sde10072099040102"), "2099-11", False, print, True)
    with models.Session() as s:
        assert not s.get(models.PastMonth, "2099-11").details
    assert past.collect_month(FakeClient(html), "2099-11", False, print, True) == 3


def test_details_stop_when_the_order_differs(env, html):
    """保存済みの着順とページが違えば、どちらも書き換えずに止める。"""
    past.collect_month(FakeClient(html), "2099-11", True, print)
    forget_details()
    with models.Session.begin() as s:
        row = s.get(models.PastRace, "20991105_中京1R")
        runners = [dict(x) for x in row.data["runners"]]
        runners[0]["place"], runners[1]["place"] = "2", "1"
        row.data = {**row.data, "runners": runners}
    with pytest.raises(ValueError, match="着順が違います"):
        past.collect_month(FakeClient(html), "2099-11", False, print, True)
    with models.Session() as s:
        assert s.get(models.PastRace, "20991105_中京1R").data["runners"] == runners


def test_details_need_the_horse_id(env, html):
    """馬の番号が1頭も読めないページは、足し終えたことにしない。"""
    past.collect_month(FakeClient(html), "2099-11", True, print)
    forget_details()

    class NoLinks(FakeClient):
        def get(self, *args, **kw):
            return super().get(*args, **kw).replace("pw01dud", "pw99xxx")

    with pytest.raises(ValueError, match="馬の番号を読み取れません"):
        past.collect_month(NoLinks(html), "2099-11", False, print, True)


def test_api_queues_details_for_finished_months(env, monkeypatch):
    c, _ = env
    monkeypatch.setattr(past, "this_month", lambda: "2026-12")
    with models.Session.begin() as s:
        s.add(models.PastMonth(ym="2026-11", done=True, odds=True))
        s.add(models.PastMonth(ym="2026-10", done=True, odds=True, details=True))
    body = {"start": "2026-10", "end": "2026-11", "details": True}
    assert c.post("/api/past", json=body).json() == {"queued": ["2026-11"]}
    with models.Session() as s:
        assert s.query(models.Job).one().payload == {"month": "2026-11", "odds": False, "details": True}


# 過去の結果を読んでよい所。足すときは、AIへの依頼に渡さないことを確かめ、ADR 0007 にも書く
MAY_READ_PAST = {"services/past.py", "api/past.py", "models.py", "main.py", "worker.py"}


def reads_past(source: str) -> bool:
    """過去の結果の表か、それを扱うモジュールを使っているか。出馬表の前走（e.past など）は数えない。"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names = {module, *(f"{module}.{x.name}" for x in node.names)}
            # 相対importは、どの場所から見た名前か分からないので、past を含めば数える
            if node.level and any("past" in name.split(".") for name in names):
                return True
        elif isinstance(node, ast.Import):
            names = {x.name for x in node.names}
        else:
            continue
        if names & {"app.services.past", "app.api.past"}:
            return True
    return bool(re.search(r"PastRace|PastMonth|past_races|past_months", source))


def test_scoring_never_reads_past_races():
    """過去のレースには人気とオッズが入る。採点とAIへの依頼からは読まない（ルール1）。

    AIへの依頼文は、採点のほかにも作る（レース選び・プロンプトの改善・動画の台本）ので、許した所のほかは全部調べる。
    """
    app = Path(__file__).resolve().parents[1] / "app"
    found = {f.relative_to(app).as_posix() for f in app.rglob("*.py") if reads_past(f.read_text("utf-8"))}
    assert found == MAY_READ_PAST


@pytest.mark.parametrize(
    "source",
    [
        "from app.models import PastRace",
        "from app.services import (\n    picks,\n    past,\n)",
        "from app.services import past as history",
        "import app.services.past",
        "from app.services.past import summary",
        "from . import past",
        "from .past import summary",
        "from ..services import past as history",
        "from ..services.past import summary",
        "QUERY = 'select odds from past_races'",
    ],
)
def test_every_way_to_read_past_races_is_found(source):
    assert reads_past(source)
    assert not reads_past("recent = e.past[:5]")


def hides_import(source: str) -> bool:
    """読み込む相手が、コードを見ても分からない書き方か（文字列で組み立てる、* でまとめて読む）。"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "importlib" or any(x.name == "*" for x in node.names):
                return True
        elif isinstance(node, ast.Import):
            if any(x.name.split(".")[0] == "importlib" for x in node.names):
                return True
        elif isinstance(node, ast.Name) and node.id == "__import__":
            return True
    return False


def test_app_never_hides_imports():
    """隠れた読み込みがあると、reads_past が過去の結果を読む所を見落とす。"""
    app = Path(__file__).resolve().parents[1] / "app"
    assert [f.relative_to(app).as_posix() for f in app.rglob("*.py") if hides_import(f.read_text("utf-8"))] == []


@pytest.mark.parametrize(
    "source",
    [
        "import importlib",
        "from importlib import import_module",
        "__import__('app.services.' + name)",
        "from app.models import *",
    ],
)
def test_every_hidden_import_is_found(source):
    assert hides_import(source)
    assert not hides_import("from app.models import Job")


class BrokenClient(FakeClient):
    """指定したページだけ、中身のないページを返す。"""

    def __init__(self, html, broken):
        super().__init__(html)
        self.broken = broken

    def get(self, path, cname, max_age, keep=True):
        page = super().get(path, cname, max_age, keep)
        return "<p>ただいま混み合っています</p>" if cname.startswith(self.broken) else page


@pytest.mark.parametrize(
    ("broken", "message", "saved"),
    [
        ("pw01srl10072099040220991106", "レースが見つかりません", 2),  # 2日目の一覧
        ("pw01sde10072099040102", "結果のページを読み取れません", 1),  # 1日目の2R
        ("pw151ou", "オッズのページを読み取れません", 0),
    ],
)
def test_broken_page_does_not_finish_the_month(env, html, broken, message, saved):
    """読めないページを「取り終わり」にしない。直った後は、残りから続ける。"""
    with pytest.raises(ValueError, match=message):
        past.collect_month(BrokenClient(html, broken), "2099-11", True, print)
    with models.Session() as s:
        assert s.query(models.PastRace).count() == saved
        assert not s.get(models.PastMonth, "2099-11").done
    assert past.collect_month(FakeClient(html), "2099-11", True, print) == 4 - saved
    with models.Session() as s:
        assert s.get(models.PastMonth, "2099-11").done
