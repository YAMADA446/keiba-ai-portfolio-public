"""答え合わせから、AIでプロンプトを直す（ADR 0016）。本物のAIは呼ばない。"""

import pytest
from app import models
from app.collector import markdown
from app.llm import revise
from app.llm.prompts import AIError
from app.review import findings
from app.scoring.engine import score_race
from helpers import PROMPT, answer, mk_j, mk_race, mk_runner, up

DATE = "2099-12-06"
PICK = "# 役割\n試験用の選び方。\n# 判定\n- 頭数が多いレースを選ぶ。\n- 1番人気が弱いレースを選ぶ。\n"
# 計算の決まりを含む、直す前の版
BASE = PROMPT.replace("# B. 採点の後", "## A-2. プログラムの項目\n- 斤量は6点\n\n# B. 採点の後")
JUDGE = "- 馬場・コース・距離・血統を0〜10点で採点する"
NAME = "カクウノハヤテ"


@pytest.fixture
def rc(env, monkeypatch):
    c, tmp = env
    folder = tmp / "picks"
    folder.mkdir()
    (folder / "選定Ver.1.0.md").write_text(PICK)
    monkeypatch.setenv("PICK_DIR", str(folder))
    up(c)
    c.post("/api/prompts", json={"name": "土台.md", "text": BASE})
    return c, folder


def race(n, date=DATE):
    return mk_race([mk_runner(i, name=NAME if i == 1 else f"馬{i}") for i in range(1, 13)], date=date, number=n)


def add(c, n, order=(9, 10, 11), payout=150_000, date=DATE, odds=True, note=""):
    """予想し、オッズと結果を入れる。採点は馬番1がいちばん高い。"""
    r = race(n, date)
    rid = c.post("/api/races/import", json={"text": markdown.render(r)}).json()["id"]
    c.post(f"/api/races/{rid}/predict")
    job = c.post("/api/ai/claim", json={}).json()
    reply = answer(r)
    for h in reply["horses"]:
        h["reason"] = f"{NAME}は距離が合う"
    c.post(f"/api/ai/{job['id']}/done", json={"data": reply, "usage": {"served_by": "t"}})
    if odds:
        with models.Session.begin() as s:
            s.add(models.OddsRow(race_id=rid, win={str(u): 1.5 + u for u in range(1, 13)}, cancelled=[]))
    body = {"outcome": {"order": list(order), "trifecta_payout": payout}, "note": note}
    assert c.put(f"/api/races/{rid}/result", json=body).status_code == 200
    return rid


def edits(*items, summary="距離の差が小さい", held=()):
    return {
        "summary": summary,
        "edits": [{"before": b, "after": a, "reason": "12レースで差が0.1点"} for b, a in items],
        "held": list(held),
    }


def ask(c, target="予想", **k):
    r = c.post("/api/revisions", json={"target": target, **k})
    assert r.status_code == 200, r.text
    return c.post("/api/ai/claim", json={}).json()


def done(c, job, data):
    c.post(f"/api/ai/{job['id']}/done", json={"data": data, "usage": {"served_by": "t"}})


def test_scoring_revision_becomes_an_unused_draft(rc):
    c, _ = rc
    add(c, 1)
    job = ask(c)
    assert f"<base>\n{BASE}\n</base>" in job["prompt"] and job["schema"]
    done(c, job, edits((JUDGE, JUDGE + "\n- 距離は近い距離の着差を重く見る"), held=["騎手の配点"]))
    listed = c.get("/api/prompts").json()
    base, draft = listed
    assert base["active"] and not draft["active"]  # 勝手には使わない
    assert draft["parent_id"] == base["id"] and "答え合わせ" in draft["reason"]
    assert "12レースで差が0.1点" in draft["note"] and "騎手の配点" in draft["note"]
    # 指した所だけが変わる
    text = c.get(f"/api/prompts/{draft['id']}.md").text
    assert text == BASE.replace(JUDGE, JUDGE + "\n- 距離は近い距離の着差を重く見る")
    last = c.get("/api/revisions").json()
    assert last["予想"]["status"] == "完了" and last["予想"]["draft_version"] == draft["version"]
    assert last["予想"]["summary"] == "距離の差が小さい" and last["レース選び"] is None


def test_scoring_material_has_no_popularity_payout_or_names(rc):
    """ルール1：採点を直す材料に、人気・オッズ・配当を入れない。個別の記録も写させない。"""
    c, _ = rc
    add(c, 1, note="距離の見方が甘かった")
    add(c, 2, note="3番人気を軽く見た")
    material = ask(c)["prompt"].split("<material>")[1]
    for word in ("人気", "オッズ", "単勝", "150,000", "150000", "円", "回収率", NAME, DATE, "20991206", "中京1R"):
        assert word not in material, word
    assert "（馬名）は距離が合う" in material
    assert "距離の見方が甘かった" in material  # 人気に触れない反省だけを渡す
    assert "大きく外した例" in material


def test_pick_revision_uses_odds_and_keeps_the_file_as_its_base(rc):
    c, _ = rc
    add(c, 1)
    add(c, 2, order=(1, 2, 3), payout=900)
    add(c, 3, odds=False)  # オッズがないレースは材料にしない
    job = ask(c, "レース選び")
    material = job["prompt"].split("<material>")[1]
    assert f"<base>\n{PICK}\n</base>" in job["prompt"]
    assert "9-10-11" in material and "150,000円" in material and "| 2 | 1 | 50.0% |" in material
    assert NAME not in material and DATE not in material
    done(c, job, edits(("- 頭数が多いレースを選ぶ。", "- 14頭以上のレースを選ぶ。")))
    base, draft = c.get("/api/prompts", params={"kind": "レース選び"}).json()
    assert base["name"] == "選定Ver.1.0.md" and draft["parent_id"] == base["id"]
    assert len(c.get("/api/prompts").json()) == 1  # 予想の一覧には混ざらない
    assert c.get("/api/picks/prompt").json()["name"] == "選定Ver.1.0.md"  # 選ぶまで、今の版のまま
    # もう一度直しても、土台を二重に残さない
    done(c, ask(c, "レース選び"), edits())
    assert len(c.get("/api/prompts", params={"kind": "レース選び"}).json()) == 2


def pick_draft(c):
    add(c, 1)
    done(c, ask(c, "レース選び"), edits(("- 頭数が多いレースを選ぶ。", "- 14頭以上のレースを選ぶ。")))
    return c.get("/api/prompts", params={"kind": "レース選び"}).json()


def test_pick_draft_can_be_tried_and_adopted(rc):
    c, _ = rc
    base, draft = pick_draft(c)

    def choose(role, id_):
        return c.put("/api/picks/prompt", json={"role": role, "id": id_}).status_code

    assert choose("挑戦", draft["id"]) == 200
    info = c.get("/api/picks/prompt").json()
    assert info["name"] == base["name"] and info["challenger"]["hash"] == draft["hash"]
    jobs = c.post("/api/picks", json={"date": DATE}).json()["jobs"]
    assert len(jobs) == 2
    systems = {c.post("/api/ai/claim", json={}).json()["system"] for _ in jobs}
    assert systems == {PICK, PICK.replace("- 頭数が多いレースを選ぶ。", "- 14頭以上のレースを選ぶ。")}

    assert choose("本命", draft["id"]) == 200  # 採用すると、挑戦からは外れる
    info = c.get("/api/picks/prompt").json()
    assert info["hash"] == draft["hash"] and info["challenger"] is None
    assert choose("本命", None) == 200  # ファイルの版に戻せる
    assert c.get("/api/picks/prompt").json()["name"] == base["name"]
    assert choose("本命", 999) == 404


def test_pick_version_can_be_imported_without_being_used(rc):
    """ファイルから取り込んだレース選びの版は、本命にも挑戦にもならない。使うかは画面で選ぶ。"""
    c, _ = rc
    text = PICK.replace("- 頭数が多いレースを選ぶ。", "- 16頭以上のレースを選ぶ。")
    body = {"kind": "レース選び", "name": "選定Ver.1.1.md", "text": text, "reason": "集計を反映"}
    bad = {**body, "text": "- 先頭が記号"}
    assert c.post("/api/prompts/check", json=bad).json()["problems"]
    assert c.post("/api/prompts", json=bad).status_code == 422
    assert c.post("/api/prompts/check", json=body).json()["problems"] == []
    made = c.post("/api/prompts", json=body).json()

    (row,) = c.get("/api/prompts", params={"kind": "レース選び"}).json()
    assert row["id"] == made["id"] and row["reason"] == "集計を反映"
    assert not row["active"] and not row["challenger"]
    info = c.get("/api/picks/prompt").json()
    assert info["name"] == "選定Ver.1.0.md" and info["challenger"] is None  # 取り込んだだけでは変わらない
    (scoring_row,) = c.get("/api/prompts").json()  # 予想の一覧には混ざらない
    assert scoring_row["active"]  # 予想の使用中の版も変わらない

    assert c.put("/api/picks/prompt", json={"role": "挑戦", "id": made["id"]}).status_code == 200
    assert c.get("/api/picks/prompt").json()["challenger"]["hash"] == made["hash"]
    # 予想の版を元にはできず、予想の「使う版」の切り替えでも選べない
    scoring = c.get("/api/prompts").json()[0]
    assert c.post("/api/prompts", json={**body, "parent_id": scoring["id"]}).status_code == 404
    assert c.put("/api/prompts/active", json={"kind": "レース選び", "id": made["id"]}).status_code == 422


def test_pick_version_never_becomes_the_scoring_prompt(rc):
    """ルール1：人気とオッズを使うレース選びの版を、採点に使わせない。逆も選べない。"""
    c, _ = rc
    _, draft = pick_draft(c)
    scoring = c.get("/api/prompts").json()[0]
    assert c.put("/api/prompts/active", json={"id": draft["id"]}).status_code == 404
    body = {"name": "x.md", "text": PROMPT, "parent_id": draft["id"]}
    assert c.post("/api/prompts", json=body).status_code == 404
    assert c.put("/api/picks/prompt", json={"role": "本命", "id": scoring["id"]}).status_code == 404
    from app.services import prompt_store

    with models.Session.begin() as s, pytest.raises(ValueError):
        prompt_store.use(s, draft["id"])
    c.put("/api/picks/prompt", json={"role": "本命", "id": draft["id"]})
    rid = c.post("/api/races/import", json={"text": markdown.render(race(5))}).json()["id"]
    c.post(f"/api/races/{rid}/predict")
    assert c.post("/api/ai/claim", json={}).json()["system"] == BASE


def test_no_edit_is_a_valid_answer(rc):
    c, _ = rc
    add(c, 1)
    done(c, ask(c), edits(summary="1レースでは判断できない"))
    last = c.get("/api/revisions").json()["予想"]
    assert (last["status"], last["draft_version"]) == ("完了", None) and "判断できない" in last["summary"]
    assert len(c.get("/api/prompts").json()) == 1


@pytest.mark.parametrize(
    ("items", "word"),
    [
        ([("書いていない文", "x")], "ありません"),
        ([("", "x")], "ありません"),
        ([("点", "x")], "2か所以上"),
        ([(JUDGE, "x"), (JUDGE[2:], "y")], "重なって"),
        ([(JUDGE, JUDGE + f"{n}") for n in range(6)], "多すぎ"),
        ([("- 斤量は6点", "- 斤量は8点")], "A-2"),  # プログラムが計算する所
        ([(JUDGE, JUDGE + "。人気も見る")], "人気"),  # 採点に人気を使わせない
        ([("印の根拠を書く。", "払戻の多い馬を書く。")], "払戻"),
        ([(JUDGE, JUDGE + "。中京１１Ｒのような条件は下げる")], "個別のレース"),
        ([(JUDGE, JUDGE + "。12/6の傾向を使う")], "個別のレース"),
        ([("## A-1. 4項目\n" + JUDGE, "")], "A-1"),
    ],
)
def test_bad_revision_is_not_saved(rc, items, word):
    c, _ = rc
    add(c, 1)
    done(c, ask(c), edits(*items))
    last = c.get("/api/revisions").json()["予想"]
    assert last["status"] == "失敗" and word in last["error"], last
    assert len(c.get("/api/prompts").json()) == 1


def test_needs_results(rc):
    c, _ = rc
    for target in ("予想", "レース選び"):
        r = c.post("/api/revisions", json={"target": target})
        assert r.status_code == 409 and "結果" in r.json()["detail"]
    add(c, 1)
    assert c.post("/api/revisions", json={"target": "予想", "date": "2099-12-07"}).status_code == 409
    assert c.post("/api/revisions", json={"target": "別"}).status_code == 422
    assert c.post("/api/revisions", json={"target": "予想", "model": "x"}).status_code == 422


def test_date_limits_the_material(rc):
    c, _ = rc
    add(c, 1)
    add(c, 2, date="2099-12-07")
    assert "全体（2レース）" in ask(c)["prompt"]
    assert "全体（1レース）" in ask(c, date=DATE)["prompt"]


def test_revision_is_never_paid(rc):
    """ルール4：枠切れでも追加請求にしない。"""
    c, _ = rc
    add(c, 1)
    job = ask(c)
    c.post(f"/api/ai/{job['id']}/fail", json={"error": "枠", "limit": True})
    assert c.get("/api/revisions").json()["予想"]["status"] == "枠切れ"
    assert c.get(f"/api/ai/{job['id']}/offer").status_code == 409
    assert c.post(f"/api/ai/{job['id']}/pay", json={"confirm": True, "max_usd": 1.0}).status_code == 409


def test_base_stays_the_one_at_request_time(rc):
    c, _ = rc
    add(c, 1)
    c.post("/api/revisions", json={"target": "予想"})
    c.post("/api/prompts", json={"name": "新しい.md", "text": PROMPT})
    job = c.post("/api/ai/claim", json={}).json()
    assert f"<base>\n{BASE}\n</base>" in job["prompt"]


def test_apply_keeps_everything_else():
    def edit(before, after):
        return revise.Edit(before=before, after=after, reason="")

    assert revise.apply("a\nb\nc\n", [edit("c", "C"), edit("a\n", "A\n")]) == "A\nb\nC\n"
    with pytest.raises(AIError):
        revise.apply("a a", [edit("a", "b")])


def test_item_gaps():
    """3着以内の馬の点が高い項目ほど、差が大きい。"""
    r = mk_race([mk_runner(n) for n in range(1, 5)])
    js = [mk_j(1, 32), mk_j(2, 32), mk_j(3, 32), mk_j(4, 16)]
    x = findings.ScoredRace(race=r, scored=score_race(r, js), order=[1, 2, 3], version="v", provider="claude")
    gaps = {g["item"]: g for g in findings.item_gaps([x])}
    assert (gaps["血統"]["gap"], gaps["血統"]["helped"]) == (4.0, 100)
    assert (gaps["斤量"]["gap"], gaps["斤量"]["helped"]) == (0, 0)
    y = findings.ScoredRace(race=r, scored=x.scored, order=[4], version="v", provider="claude")
    assert findings.item_gaps([y])[0]["gap"] < 0


@pytest.mark.parametrize(
    ("favorite", "band"), [(2.4, "2.4倍以下"), (2.5, "2.5〜3.4倍"), (3.4, "2.5〜3.4倍"), (3.5, "3.5倍以上")]
)
def test_favorite_band(favorite, band):
    r = mk_race([mk_runner(1), mk_runner(2)])
    assert findings.favorite_band(findings.OddsRace(r, {1: favorite, 2: 30.0}, [1, 2], 100)) == band


@pytest.mark.parametrize(("n", "band"), [(11, "11頭以下"), (12, "12〜13頭"), (14, "14〜15頭"), (16, "16頭以上")])
def test_field_band(n, band):
    assert findings.field_band(mk_race([mk_runner(i) for i in range(1, n + 1)])) == band
