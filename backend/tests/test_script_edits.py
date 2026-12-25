"""台本を画面で直す（ADR 0022）。本物のAI・VOICEVOX・YouTube は呼ばない。"""

import pytest
from app import models
from app.services import ai_queue, day_plans, videos
from app.video import render
from test_video import add_result, claim_script, locked_plan, script_for, silence


@pytest.fixture
def made(env, tmp_path, monkeypatch):
    """完成した動画1本。(client, 番号)"""
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    said = []
    monkeypatch.setattr(render, "synthesize", lambda text, **_: said.append(text) or silence())
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    finish(vid)
    return c, vid, said


def finish(vid: int) -> None:
    """worker の代わりに、待っている動画を作る。"""
    videos.make(vid, lambda _: None)
    with models.Session.begin() as s:
        for job in day_plans.pending(s, ["video"]):
            job.status = "完了"


def body_of(view: dict, **changes) -> dict:
    scenes = [{"id": s["id"], "lines": view["script"]["scenes"][s["id"]]} for s in view["scenes"]]
    return {"title": view["script"]["title"], "scenes": scenes, "version": view["version"], **changes}


def test_edit_is_kept_and_goes_into_the_video(made):
    c, vid, said = made
    url = f"/api/videos/{vid}/script"
    view = c.get(url).json()
    assert view["scenes"][0]["heading"] == "2099年12月6日 1日の予想まとめ" and view["scenes"][0]["table"]
    assert view["original"] is None and view["pending"] is False and view["busy"] is False

    body = body_of(view)
    body["scenes"][0]["lines"] = [
        {"speaker": "四国めたん", "text": " 今日も\nやるわよ "},
        {"speaker": "ずんだもん", "text": "2099-12-06の予想なのだ"},
    ]
    r = c.put(url, json=body)
    assert r.status_code == 200, r.text
    after = r.json()
    # 改行は字幕に入れず、日付の書き方もそろえる。AIの枠は使わない
    assert [x["text"] for x in after["script"]["scenes"]["opening"]] == [
        "今日も やるわよ",
        "2099年12月6日の予想なのだ",
    ]
    assert after["original"]["scenes"] == view["script"]["scenes"] and after["pending"] is True
    with models.Session() as s:
        assert not day_plans.pending(s, [*ai_queue.AI_KINDS, "video"])
    item = c.get(f"/api/videos/{vid}").json()
    assert item["edited"] and item["pending"] and "今日も" in str(item["script"])

    # 作り直すと、直したセリフを読み上げる
    said.clear()
    assert c.post(f"/api/videos/{vid}/render").status_code == 200
    finish(vid)
    assert said[0] == "今日も やるわよ"
    item = c.get(f"/api/videos/{vid}").json()
    assert item["edited"] and not item["pending"]

    # AIの台本に戻して保存すると、「直した」ではなくなる
    now = c.get(url).json()
    back = {**body_of(now), **body_of({**now, "script": now["original"]})}
    r = c.put(url, json=back).json()
    assert r["original"] is None and r["pending"] is True
    assert not c.get(f"/api/videos/{vid}").json()["edited"]


def test_save_can_start_the_video_and_waits_while_making(made):
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    body = body_of(c.get(url).json(), render=True)
    body["scenes"][0]["lines"][0]["text"] = "はじめるのだ"
    after = c.put(url, json=body).json()
    assert after["busy"] is True
    with models.Session() as s:
        assert [j.payload["video_id"] for j in day_plans.pending(s, ["video"])] == [vid]
    # 作っている間は直せない
    r = c.put(url, json=body_of(after))
    assert r.status_code == 409 and "動画を作っています" in r.json()["detail"]


@pytest.mark.parametrize(
    "lines, message",
    [
        ([("ずんだもん", "99番が来るのだ")], "この場面にない馬番があります（99番）"),
        ([("ずんだもん", "的中率は87%なのだ")], "材料にない数字があります（87）"),
        ([("ずんだもん", "必ず当たるのだ")], "使えない言い回しがあります：必ず当た"),
        ([("ずんだもん", "1番人気なのだ")], "使えない言い回しがあります：人気"),
        ([("ずんだもん", "あ" * 81)], "セリフは1〜80文字"),
        ([("ずんだもん", "  ")], "セリフは1〜80文字"),
        ([], "セリフは1〜8個"),
        ([("ずんだもん", "なのだ")] * 9, "セリフは1〜8個"),
        ([("知らない人", "やあ")], "台本の形が正しくありません"),
    ],
)
def test_edit_passes_the_same_check_as_the_ai(made, lines, message):
    """利用者が直しても、AIの台本と同じ検査に通らなければ何も残さない。"""
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    view = c.get(url).json()
    body = body_of(view, render=True)
    body["scenes"][1]["lines"] = [{"speaker": s, "text": t} for s, t in lines]
    r = c.put(url, json=body)
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    if "馬番" in message or "数字" in message:  # 場面は、id ではなく見出しで伝える
        assert r.json()["detail"].startswith(view["scenes"][1]["heading"])
    assert c.get(url).json() == view


def test_scenes_and_speakers_cannot_be_dropped(made):
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    view = c.get(url).json()
    body = body_of(view)
    assert "場面の並び" in c.put(url, json={**body, "scenes": body["scenes"][1:]}).json()["detail"]
    alone = [{**s, "lines": [{**x, "speaker": "ずんだもん"} for x in s["lines"]]} for s in body["scenes"]]
    assert "四国めたんのセリフがありません" in c.put(url, json={**body, "scenes": alone}).json()["detail"]
    assert c.get(url).json() == view


def test_edit_from_an_old_page_is_refused(made):
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    old = body_of(c.get(url).json())
    new = body_of(c.get(url).json())
    new["scenes"][0]["lines"][0]["text"] = "先に直したのだ"
    assert c.put(url, json=new).status_code == 200
    r = c.put(url, json=old)
    assert r.status_code == 409 and "読み直して" in r.json()["detail"]


def test_title_only_does_not_need_a_new_video(made):
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    r = c.put(url, json=body_of(c.get(url).json(), title="新しい題名なのだ")).json()
    assert r["pending"] is False and r["original"]["title"] == "2099年12月6日の予想なのだ"
    assert c.get(f"/api/videos/{vid}").json()["title"] == "新しい題名なのだ"
    assert c.put(url, json=body_of(r, title=" ")).status_code == 422
    # 何も変えずに保存しても、「直した」にはならない
    assert c.put(url, json=body_of(r)).json() == r


def test_old_single_speaker_script_can_be_opened(made):
    c, vid, _ = made
    with models.Session.begin() as s:
        video = s.get(models.VideoRow, vid)
        video.script = {"title": "昔", "scenes": {k: ["話すのだ"] for k in video.script["scenes"]}}
    view = c.get(f"/api/videos/{vid}/script").json()
    assert view["script"]["scenes"]["opening"] == [{"speaker": "ずんだもん", "text": "話すのだ"}]


def test_script_that_no_longer_fits_is_explained(made):
    c, vid, _ = made
    with models.Session.begin() as s:
        s.get(models.VideoRow, vid).results = True
        race_id = s.get(models.DayPlan, 1).locked["items"][0]["id"]
    add_result(race_id)  # 結果の場面が増えた
    r = c.get(f"/api/videos/{vid}/script")
    assert r.status_code == 409 and "場面が変わりました" in r.json()["detail"]
    with models.Session.begin() as s:
        s.get(models.VideoRow, vid).script = None
    assert "まだありません" in c.get(f"/api/videos/{vid}/script").json()["detail"]
    assert c.get("/api/videos/99/script").status_code == 404


@pytest.mark.parametrize("status", ["待ち", "上げています"])
def test_script_and_video_do_not_change_while_uploading(made, status):
    """上げると決めた動画が、送る前や途中で入れ替わったり、台本と食い違ったりしない。"""
    c, vid, _ = made
    url = f"/api/videos/{vid}/script"
    view = c.get(url).json()
    with models.Session.begin() as s:
        values = {"video_id": vid, "channel_id": "", "title": "t", "description": "", "privacy": "private"}
        s.add(models.YoutubeUpload(**values, status=status))
    body = body_of(c.get(url).json())
    body["scenes"][0]["lines"][0]["text"] = "直したのだ"
    for r in (c.put(url, json=body), c.post(f"/api/videos/{vid}/render")):
        assert r.status_code == 409 and "上げているところ" in r.json()["detail"]
    assert c.get(url).json() == view
    with models.Session.begin() as s:
        assert not day_plans.pending(s, ["video"])
        s.query(models.YoutubeUpload).one().status = "完了"
    assert c.put(url, json=body).status_code == 200
