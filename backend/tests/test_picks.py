"""荒れるレースを選ぶ仕事と、版ごとの比べ方（ADR 0008）。"""

from pathlib import Path

import pytest
from app import models
from app.collector import markdown
from app.llm import picks as llm_picks
from app.llm import prompts, revise
from app.scoring import highpay
from app.services import jra_tasks
from helpers import answer, mk_race, mk_run, mk_runner, up

DATE = "2099-12-06"
PICK = "# 役割\n試験用の選び方。\n# 判定\n頭数が多いレースを選ぶ。\n"


@pytest.fixture
def pc(env, monkeypatch):
    c, tmp = env
    folder = tmp / "picks"
    (folder / "過去版").mkdir(parents=True)
    (folder / "大穴レース選定Ver.1.0.md").write_text(PICK)
    (folder / "過去版" / "大穴レース選定Ver.0.9.md").write_text("古い版")
    monkeypatch.setenv("PICK_DIR", str(folder))
    up(c)
    return c, folder


def race(n):
    return mk_race([mk_runner(i) for i in range(1, 13)], date=DATE, number=n)


def add(c, n, scored=True, odds=True):
    """レースを取り込み、採点し、オッズを入れる。"""
    rid = c.post("/api/races/import", json={"text": markdown.render(race(n))}).json()["id"]
    if scored:
        c.post(f"/api/races/{rid}/predict")
        job = c.post("/api/ai/claim", json={}).json()
        assert "オッズ" not in job["prompt"] and "人気" not in job["prompt"]
        c.post(f"/api/ai/{job['id']}/done", json={"data": answer(race(n)), "usage": {"served_by": "t"}})
    if odds:
        with models.Session.begin() as s:
            s.add(models.OddsRow(race_id=rid, win={str(u): 1.5 + u for u in range(1, 13)}, cancelled=[]))
    return rid


def reply(keys, picked=(), **k):
    races = [
        {"key": key, "score": 80 if key in picked else 30, "picked": key in picked, "reason": "r", "longshots": []}
        for key in keys
    ]
    return {"races": races, "summary": "まとめ", **k}


def run_pick(c, picked=(), keys=None):
    r = c.post("/api/picks", json={"date": DATE, "provider": "claude"})
    assert r.status_code == 200, r.text
    job = c.post("/api/ai/claim", json={}).json()
    keys = (
        keys if keys is not None else [line.split("key: ")[1] for line in job["prompt"].splitlines() if "key: " in line]
    )
    c.post(f"/api/ai/{job['id']}/done", json={"data": reply(keys, picked), "usage": {"served_by": "t"}})
    return job


def test_pick_uses_the_current_version_and_keeps_the_record(pc):
    c, _ = pc
    ids = [add(c, 1), add(c, 2)]
    job = run_pick(c, picked=["20991206_中京1R"])
    # 選び方のプロンプトは今の版（過去版/ は使わない）。採点のプロンプトは使わない
    assert job["system"] == PICK and job["schema"]
    assert "単勝" in job["prompt"] and "| 1 | 馬1 |" in job["prompt"]
    got = c.get("/api/picks", params={"date": DATE}).json()
    assert len(got) == 1
    rec = got[0]
    assert rec["prompt_name"] == "大穴レース選定Ver.1.0.md" and rec["prompt_hash"] and rec["summary"] == "まとめ"
    assert [(x["race_id"], x["picked"]) for x in rec["items"]] == [(ids[0], True), (ids[1], False)]
    assert c.get("/api/picks/prompt").json()["name"] == "大穴レース選定Ver.1.0.md"
    # 材料の全文は記録に残し、処理の一覧には残さない
    with models.Session() as s:
        assert "| 1 | 馬1 |" in s.query(models.PickRow).one().input_text
        pick_job = s.query(models.Job).filter_by(kind="pick").one()
        assert pick_job.status == "完了" and "input" not in pick_job.payload["snapshot"]


def row_of(**k):
    """1頭だけのレースの表から、その馬の行を「見出し: 値」で返す。"""
    race = mk_race([mk_runner(1, **k)])
    lines = [x for x in llm_picks.pick_input([(race, {1: 2.5})]).splitlines() if x.startswith("| ")]
    head, row = ([cell.strip() for cell in line.strip("|").split("|")] for line in lines)
    assert len(head) == len(row)
    return dict(zip(head, row, strict=True))


def test_pick_material_has_weight_jockey_and_interval():
    recent = [mk_run(place="3", jockey="架空 二郎")]
    row = row_of(
        **{"weight": 57.5, "jockey": "▲架空 太郎", "jockey_rate": 12.3, "interval_days": 35, "recent": recent},
        **{"prev_jockey": "架空 二郎", "prev_jockey_rate": 8.0},
    )
    assert row["斤量(kg)"] == "57.5" and row["直近の出走から"] == "35日"
    assert (
        row["騎手（勝率）"] == "▲架空 太郎（12.3%）"
        and row["直近の出走の騎手（勝率）"] == "架空 二郎（8.0%）から乗り替わり"
    )
    # 減量の記号と空白が違うだけなら、同じ騎手
    row = row_of(jockey="▲架空 太郎", prev_jockey="架空太郎", recent=recent)
    assert row["直近の出走の騎手（勝率）"] == "継続"


def test_pick_material_tells_missing_from_no_previous_run():
    """ルール5：取れなかった値は「未取得」。前走がない馬とは分ける。"""
    none = {"weight": None, "jockey": "未取得", "jockey_rate": None, "interval_days": None, "prev_jockey_rate": None}
    row = row_of(**none, prev_jockey=None, recent=[mk_run(place="3")])
    assert row["斤量(kg)"] == row["直近の出走から"] == row["直近の出走の騎手（勝率）"] == "未取得"
    assert row["騎手（勝率）"] == "未取得"
    row = row_of(**none, prev_jockey=None, recent=[])
    assert row["直近の出走から"] == row["直近の出走の騎手（勝率）"] == "前走なし"
    # 取消・除外は出走に数えない
    row = row_of(**none, prev_jockey=None, recent=[mk_run(place="取消")])
    assert row["直近の出走から"] == row["直近の出走の騎手（勝率）"] == "前走なし"
    # 今回の騎手が分からなければ、乗り替わりとは言わない
    row = row_of(**none, prev_jockey="架空 二郎", recent=[mk_run(place="3")])
    assert row["直近の出走の騎手（勝率）"] == "架空 二郎（勝率は未取得）"


def test_pick_material_has_older_runs_in_short():
    runs = [mk_run(place="1"), mk_run(place="2")]
    runs += [
        mk_run(surface="芝", distance=1600, place="5", field_size=16, margin=0.8),
        mk_run(place="中止"),
        mk_run(surface="ダート", distance=None, place="1", field_size=None, margin=0.0),
    ]
    row = row_of(recent=runs)
    # 上がり3Fを足した（2026-12-21）。取れていない走りは「上がり未取得」、中止には書かない
    assert (
        row["3〜5走前"]
        == "芝1600m 5着/16頭 +0.8秒 上がり未取得、ダート1800m 中止、ダート距離未取得 1着 +0.0秒 上がり未取得"
    )
    assert row_of(recent=runs[:2])["3〜5走前"] == "なし"
    assert row_of(recent=runs[:3])["3〜5走前"] == "芝1600m 5着/16頭 +0.8秒 上がり未取得"
    # 着差が取れないときは、0秒と区別して書く
    row = row_of(recent=[*runs[:2], mk_run(place="3", field_size=10)])
    assert row["3〜5走前"] == "ダート1800m 3着/10頭 着差未取得 上がり未取得"
    assert row_of(recent=[mk_run(place="3"), *runs[1:2]])["前走"].endswith("3着 着差未取得 上がり未取得")


def test_pick_material_has_last3f_and_trainer():
    runs = [mk_run(place="3", margin=0.2, last3f=35.4), mk_run(place="1", margin=0.0)]
    runs += [mk_run(place="5", field_size=16, margin=0.8, last3f=36.0), mk_run(place="中止")]
    row = row_of(trainer="架空 一郎（栗東）", recent=runs)
    assert row["調教師"] == "架空 一郎（栗東）"
    assert row["前走"].endswith("3着 +0.2秒 上がり35.4秒") and row["前々走"].endswith("1着 +0.0秒 上がり未取得")
    # 中止の走りには上がりを書かない
    assert row["3〜5走前"] == "ダート1800m 5着/16頭 +0.8秒 上がり36.0、ダート1800m 中止"
    assert row_of()["調教師"] == "未取得"


def test_pick_material_has_body_weight_of_the_day():
    """当日の馬体重は、オッズと一緒に読んだときだけ。発表前は「未発表」、読んでいなければ「未取得」。"""
    race = mk_race([mk_runner(1), mk_runner(2), mk_runner(3)])
    odds = {1: 2.0, 2: 3.0, 3: 4.0}

    def column(body):
        lines = llm_picks.pick_input([(race, odds)], {race.key: body}).splitlines()
        rows = [x for x in lines if x.startswith("| ")]
        head = [c.strip() for c in rows[0].strip("|").split("|")]
        return [dict(zip(head, (c.strip() for c in r.strip("|").split("|")), strict=True)) for r in rows[1:]]

    got = column({"1": [524, 4], "2": [480, None], "3": [None, None]})
    assert [x["当日の馬体重"] for x in got] == ["524kg（+4）", "480kg（増減の表示なし）", "計量できず"]
    assert column({"1": [524, 4]})[2]["当日の馬体重"] == "未発表"
    assert {x["当日の馬体重"] for x in column(None)} == {"未取得"}
    assert {x["当日の馬体重"] for x in column({})} == {"未発表"}


def test_odds_fetch_keeps_body_weight(pc, html):
    """オッズを取るときに、同じページの当日の馬体重も残す。通信は増やさない。"""
    c, _ = pc
    rid = add(c, 1)
    page = "pw151ouS307202604020120991206Z/BB"
    read = []

    class Fake:
        def __init__(self, odds_page):
            self.odds_page = odds_page

        def get(self, path, cname, age):
            read.append(cname)
            if cname == jra_tasks.TOP_ODDS:
                return "pw15orl10072026040220991206/AA"
            if cname == "pw15orl10072026040220991206/AA":
                return page
            assert cname == page
            return self.odds_page

    assert jra_tasks.fetch_odds(Fake(html("odds")), DATE, lambda s: None) == 1
    assert read.count(page) == 1
    with models.Session() as s:
        row = s.get(models.OddsRow, rid)
        assert row.body == {"1": [524, 4], "2": [480, 0], "4": [None, None], "5": [500, -12]}
    # 取り直したページで馬体重が空になっても、前に取れた値は消さない。欄がないページでも消さない
    blank = html("odds").replace("524 (+4)", "")
    no_column = html("odds").replace('class="h_weight"', 'class="x"')
    for later in (blank, no_column):
        assert jra_tasks.fetch_odds(Fake(later), DATE, lambda s: None) == 1
        with models.Session() as s:
            assert s.get(models.OddsRow, rid).body["1"] == [524, 4]
    # 選ぶ材料に入る
    job = run_pick(c)
    assert "524kg（+4）" in job["prompt"]


def test_pick_material_has_the_chance_from_win_odds():
    """見込みは、買い目と同じ単勝オッズからの計算（ADR 0029）。オッズは採点の後にだけ使う。"""
    race = mk_race([mk_runner(i) for i in range(1, 13)])
    odds = {u: 1.5 + u for u in range(1, 13)}
    text = llm_picks.pick_input([(race, odds)])
    assert f"10万円以上の見込み {highpay.chance(odds):.0%}" in text
    # 取消の馬は見込みの計算に入れない
    race.runners[0].cancelled = True
    live = {u: o for u, o in odds.items() if u != 1}
    assert f"10万円以上の見込み {highpay.chance(live):.0%}" in llm_picks.pick_input([(race, odds)])
    # 単勝が欠けた馬がいる、または3頭に満たないときは計算しない
    assert "10万円以上の見込み 未取得" in llm_picks.pick_input([(race, {u: o for u, o in live.items() if u != 2})])
    small = mk_race([mk_runner(1), mk_runner(2)])
    assert "10万円以上の見込み 未取得" in llm_picks.pick_input([(small, {1: 2.0, 2: 3.0})])


def test_scoring_request_never_uses_the_picking_material():
    """ルール1：見込みと選ぶ材料は、採点の依頼を作る所から使わない。"""
    source = (Path(prompts.__file__)).read_text("utf-8")
    assert "highpay" not in source and "picks" not in source


def test_revise_knows_what_the_pick_material_has():
    """プロンプトをAIで直すときの決まりと、実際に渡す材料をそろえる。"""
    rules = revise.RULES[revise.PICKING]
    words = ("斤量", "騎手", "前走からの日数", "3〜5走前", "10万円以上の見込み", "上がり3F", "調教師", "当日の馬体重")
    assert all(x in rules for x in words)


def test_pick_needs_scoring_and_odds_first(pc):
    """ルール1：選ぶ材料には人気とオッズが入る。採点の済んでいないレースは材料にしない。"""
    c, _ = pc
    r = c.post("/api/picks", json={"date": DATE})
    assert r.status_code == 409 and "オッズ" in r.json()["detail"]
    add(c, 1, scored=False)
    add(c, 2, odds=False)
    assert c.post("/api/picks", json={"date": DATE}).status_code == 409
    add(c, 3)
    job = run_pick(c)
    assert "中京3R" in job["prompt"] and "中京1R" not in job["prompt"] and "中京2R" not in job["prompt"]


def test_pick_never_changes_scoring_and_never_reaches_the_scoring_request(pc):
    c, _ = pc
    rid = add(c, 1)
    before = c.get(f"/api/races/{rid}").json()["prediction"]
    run_pick(c, picked=["20991206_中京1R"])
    after = c.get(f"/api/races/{rid}").json()["prediction"]
    assert after["scored"] == before["scored"] and after["marks"] == before["marks"]
    # 選んだ後に採点し直しても、採点の依頼には選び方も人気も入らない
    c.post(f"/api/races/{rid}/predict")
    job = c.post("/api/ai/claim", json={}).json()
    assert job["system"] != PICK and "頭数が多い" not in job["prompt"]
    assert "人気" not in job["prompt"] and "オッズ" not in job["prompt"] and "単勝" not in job["prompt"]


@pytest.mark.parametrize("keys", [[], ["20991206_中京1R", "20991206_中京1R"], ["20991206_中京1R", "20991206_x"]])
def test_bad_answer_is_not_saved(pc, keys):
    c, _ = pc
    add(c, 1)
    run_pick(c, keys=keys)
    assert c.get("/api/picks", params={"date": DATE}).json() == []
    assert next(j for j in c.get("/api/jobs").json() if j["kind"] == "pick")["status"] == "失敗"


def test_record_is_frozen(pc):
    c, _ = pc
    add(c, 1)
    run_pick(c)
    with pytest.raises(ValueError, match="変更できません"), models.Session.begin() as s:
        s.query(models.PickRow).one().summary = "書き換え"
    with pytest.raises(ValueError, match="変更できません"), models.Session.begin() as s:
        row = s.query(models.PickRow).one()
        row.items = [{**x, "picked": True} for x in row.items]


def test_changed_version_is_not_requested(pc):
    """依頼した後で版が変わったら、その依頼は出さない（どの版で選んだか分からなくなる）。"""
    c, folder = pc
    add(c, 1)
    c.post("/api/picks", json={"date": DATE})
    (folder / "大穴レース選定Ver.1.0.md").write_text(PICK + "追記\n")
    assert c.post("/api/ai/claim", json={}).json() is None
    assert "変わりました" in next(j for j in c.get("/api/jobs").json() if j["kind"] == "pick")["error"]


def test_version_must_be_one_file(pc):
    c, folder = pc
    (folder / "大穴レース選定Ver.1.1.md").write_text(PICK)
    p = c.get("/api/picks/prompt").json()
    assert p["name"] is None and "過去版" in p["problem"]
    add(c, 1)
    assert c.post("/api/picks", json={"date": DATE}).status_code == 409


def test_pick_is_never_paid(pc):
    """追加料金にしない。枠切れなら、枠が戻るのを待つ（ルール4）。"""
    c, _ = pc
    add(c, 1)
    c.post("/api/picks", json={"date": DATE})
    job = c.post("/api/ai/claim", json={}).json()
    c.post(f"/api/ai/{job['id']}/fail", json={"error": "枠", "limit": True})
    assert c.get(f"/api/ai/{job['id']}/offer").status_code == 409
    assert c.post(f"/api/ai/{job['id']}/pay", json={"confirm": True, "max_usd": 1.0}).status_code == 409


def result(c, rid, payout):
    c.put(f"/api/races/{rid}/result", json={"outcome": {"order": [1, 2, 3], "trifecta_payout": payout}})


def test_stats_by_version(pc):
    c, folder = pc
    ids = [add(c, n) for n in (1, 2, 3)]
    run_pick(c, picked=["20991206_中京1R"])  # 同じ日・同じ版で選び直したら、最後だけを数える
    run_pick(c, picked=["20991206_中京1R", "20991206_中京2R"])
    for rid, payout in zip(ids, (150_000, 99_999), strict=False):
        result(c, rid, payout)  # 3Rは結果待ち
    (folder / "大穴レース選定Ver.1.0.md").rename(folder / "過去版" / "大穴レース選定Ver.1.0.md")
    (folder / "大穴レース選定Ver.1.1.md").write_text(PICK + "新しい基準\n")
    run_pick(c, picked=["20991206_中京3R"])
    d = c.get("/api/picks/stats").json()
    assert d["target"] == 100_000
    v1, v2 = d["versions"]
    assert v1["name"] == "大穴レース選定Ver.1.0.md" and v1["days"] == 1
    assert v1["picked"] == {"races": 2, "settled": 2, "big": 1, "rate": 50.0, "median": 124_999}
    assert v1["others"] == {"races": 1, "settled": 0, "big": 0, "rate": None, "median": None}
    assert v2["name"] == "大穴レース選定Ver.1.1.md" and v2["hash"] != v1["hash"]
    assert v2["picked"]["races"] == 1 and v2["others"]["big"] == 1
    # 一覧には、結果の配当も付ける
    items = c.get("/api/picks", params={"date": DATE}).json()[0]["items"]
    assert {x["key"]: x["trifecta"] for x in items}["20991206_中京1R"] == 150_000


# --- 2つの版を同じ日に並べて比べる（ADR 0010） ---

CHALLENGER = "# 役割\n試験用の選び方（挑戦）。\n# 判定\n1番人気が弱いレースを選ぶ。\n"


def challenger(folder, text=CHALLENGER, name="大穴レース選定Ver.1.1.md"):
    (folder / "挑戦").mkdir(exist_ok=True)
    (folder / "挑戦" / name).write_text(text)


def answer_all(c, picks_by_system):
    """待っている選ぶ仕事に、版ごとの答えを返す。返した版の本文を、返した順に返す。"""
    seen = []
    while (job := c.post("/api/ai/claim", json={}).json()) is not None:
        keys = [line.split("key: ")[1] for line in job["prompt"].splitlines() if "key: " in line]
        picked = picks_by_system[job["system"]]
        c.post(f"/api/ai/{job['id']}/done", json={"data": reply(keys, picked), "usage": {"served_by": "t"}})
        seen.append(job["system"])
    return seen


def test_challenger_is_picked_on_the_same_day(pc):
    c, folder = pc
    challenger(folder)
    add(c, 1)
    info = c.get("/api/picks/prompt").json()
    assert info["name"] == "大穴レース選定Ver.1.0.md" and info["challenger"]["name"] == "大穴レース選定Ver.1.1.md"
    r = c.post("/api/picks", json={"date": DATE})
    assert r.status_code == 200 and len(r.json()["jobs"]) == 2
    assert sorted(answer_all(c, {PICK: [], CHALLENGER: []})) == sorted([PICK, CHALLENGER])
    got = c.get("/api/picks", params={"date": DATE}).json()
    assert {x["prompt_name"]: x["role"] for x in got} == {
        "大穴レース選定Ver.1.0.md": "本命",
        "大穴レース選定Ver.1.1.md": "挑戦",
    }


def test_without_challenger_only_the_current_version_runs(pc):
    c, _ = pc
    add(c, 1)
    assert c.get("/api/picks/prompt").json()["challenger"] is None
    assert len(c.post("/api/picks", json={"date": DATE}).json()["jobs"]) == 1


@pytest.mark.parametrize("case", ["two", "same"])
def test_challenger_must_be_one_different_file(pc, case):
    c, folder = pc
    if case == "two":
        challenger(folder)
        challenger(folder, CHALLENGER + "別案\n", "大穴レース選定Ver.1.2.md")
    else:
        challenger(folder, PICK)  # 本命と同じ中身では比べられない
    add(c, 1)
    info = c.get("/api/picks/prompt").json()
    assert info["challenger"] is None and info["challenger_problem"]
    assert c.post("/api/picks", json={"date": DATE}).status_code == 409


def test_changed_challenger_is_not_requested(pc):
    c, folder = pc
    challenger(folder)
    add(c, 1)
    c.post("/api/picks", json={"date": DATE})
    challenger(folder, CHALLENGER + "追記\n")
    systems = []
    while (job := c.post("/api/ai/claim", json={}).json()) is not None:
        systems.append(job["system"])
    assert systems == [PICK]  # 挑戦の依頼は、中身が変わったので出さない
    assert any("変わりました" in (j["error"] or "") for j in c.get("/api/jobs").json() if j["kind"] == "pick")


def test_compare_on_the_same_races(pc):
    c, folder = pc
    ids = [add(c, n) for n in (1, 2, 3, 4)]
    challenger(folder)
    c.post("/api/picks", json={"date": DATE})
    answer_all(
        c,
        {
            PICK: ["20991206_中京1R", "20991206_中京2R"],
            CHALLENGER: ["20991206_中京2R", "20991206_中京3R"],
        },
    )
    for rid, payout in zip(ids, (150_000, 50_000, 200_000, 3_000), strict=True):
        result(c, rid, payout)
    pairs = c.get("/api/picks/compare").json()["pairs"]
    assert len(pairs) == 1
    p = pairs[0]
    assert (p["a"]["name"], p["b"]["name"], p["days"]) == ("大穴レース選定Ver.1.0.md", "大穴レース選定Ver.1.1.md", 1)
    g = p["groups"]
    assert (g["both"]["races"], g["both"]["big"]) == (1, 0)  # 2R
    assert (g["a_only"]["races"], g["a_only"]["big"]) == (1, 1)  # 1R
    assert (g["b_only"]["races"], g["b_only"]["big"]) == (1, 1)  # 3R
    assert (g["neither"]["races"], g["neither"]["big"]) == (1, 0)  # 4R
    assert (g["all"]["races"], g["all"]["big"], g["all"]["rate"]) == (4, 2, 50.0)


def test_versions_used_on_different_days_are_not_paired(pc):
    """別々の日に使った版は、同じレースで比べられないので並べない。"""
    c, folder = pc
    add(c, 1)
    run_pick(c)
    (folder / "大穴レース選定Ver.1.0.md").rename(folder / "過去版" / "大穴レース選定Ver.1.0.md")
    (folder / "大穴レース選定Ver.1.1.md").write_text(CHALLENGER)
    with models.Session.begin() as s:
        row = s.query(models.PickRow).one()
        s.add(
            models.PickRow(
                **{
                    **{k: getattr(row, k) for k in ("provider", "model", "items", "summary", "input_text", "usage")},
                    "date": "2099-12-07",
                    "prompt_name": "大穴レース選定Ver.1.1.md",
                    "prompt_hash": "zzz",
                }
            )
        )
    assert c.get("/api/picks/compare").json()["pairs"] == []


def test_different_ais_are_not_mixed(pc):
    """同じ日でも、違うAIで選んだ記録どうしは比べない。"""
    c, _ = pc
    add(c, 1)
    run_pick(c)
    with models.Session.begin() as s:
        row = s.query(models.PickRow).one()
        keep = ("date", "model", "items", "summary", "input_text", "usage")
        s.add(
            models.PickRow(
                **{k: getattr(row, k) for k in keep}, provider="gemini", prompt_name="別.md", prompt_hash="zzz"
            )
        )
    assert c.get("/api/picks/compare").json()["pairs"] == []
