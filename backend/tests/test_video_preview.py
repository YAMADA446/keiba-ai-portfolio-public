"""動画を作る前の試し見（ADR 0024）。本物のAI・VOICEVOX は呼ばない。"""

import io
import json

import pytest
from app import models
from app.services import day_plans, videos, youtube
from app.video import character, render
from PIL import Image, ImageChops
from test_video import claim_script, locked_plan, script_for, silence
from test_video_settings import picture, studio  # noqa: F401  フィクスチャ


@pytest.fixture
def held(studio, monkeypatch):  # noqa: F811
    """台本ができたところで止めた動画。(client, 素材のフォルダ, 番号, 場面)"""
    c, assets, _ = studio
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "hold": True}).json()["id"]
    job = claim_script(c)
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    assert c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}}).status_code == 200
    return c, assets, vid, found


def waiting() -> list:
    with models.Session() as s:
        return day_plans.pending(s, ["video"])


def test_held_video_waits_until_the_user_starts_it(held, monkeypatch):
    c, _, vid, _ = held
    assert waiting() == []  # 台本ができても、動画は作り始めない
    item = c.get(f"/api/videos/{vid}").json()
    assert (item["state"], item["busy"], item["file"]) == ("台本の確認待ち", False, False)
    view = c.get(f"/api/videos/{vid}/script").json()
    assert (view["made"], view["pending"], view["gap_ms"]) == (False, False, 350)
    # つながっていても、動画がないので YouTube には上げられない
    monkeypatch.setattr(youtube, "_connected_channel", lambda row: None)
    r = c.post(f"/api/videos/{vid}/youtube", json={"title": "架空", "description": "", "confirm": True})
    assert r.status_code == 409 and "動画のファイルがありません" in r.json()["detail"]

    # 台本を変えずに「保存して動画を作る」を押しても、作り始める
    scenes = [{"id": s["id"], "lines": view["script"]["scenes"][s["id"]]} for s in view["scenes"]]
    body = {"title": view["script"]["title"], "scenes": scenes, "version": view["version"], "render": True}
    assert c.put(f"/api/videos/{vid}/script", json=body).status_code == 200
    assert [job.payload["video_id"] for job in waiting()] == [vid]
    monkeypatch.setattr(render, "synthesize", lambda *_, **__: silence())
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)
    with models.Session.begin() as s:
        for job in day_plans.pending(s, ["video"]):
            job.status = "完了"
    assert c.get(f"/api/videos/{vid}").json()["state"] == "完成"
    assert c.get(f"/api/videos/{vid}/script").json()["made"] is True


def shot(c, vid, **changes):
    body = {"scene": "opening", "speaker": "ずんだもん", "text": "架空なのだ", **changes}
    return c.post(f"/api/videos/{vid}/frame", json=body)


def test_frame_is_the_picture_in_the_video(held, tmp_path):
    """試し見の絵は、動画に入る絵（目を開けて口を閉じた所）と同じ。"""
    c, assets, vid, found = held
    for name, color in (("ずんだもん", (0, 200, 0, 255)), ("四国めたん", (200, 0, 0, 255))):
        (assets / name).mkdir()
        (assets / name / "normal_open_closed.png").write_bytes(picture(color=color))
        (assets / name / "character.json").write_text(json.dumps({"moods": ["normal"]}))
    made = c.post("/api/video-layouts", json={"name": "濃い帯", "settings": {"header_color": "#101010"}}).json()["id"]
    c.post("/api/video-layouts/use", json={"id": made})
    r = shot(c, vid, speaker="四国めたん", text="保存していない\nセリフ")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    got = Image.open(io.BytesIO(r.content))

    said = render.Spoken("四国めたん", "保存していない セリフ", silence(), 1.0)
    with models.Session() as s:
        from app.services import video_settings
        from app.video.layout import read

        layout = read(video_settings.active_layout(s)["settings"])
    ((name, _),) = render._frames(tmp_path, 1, found[0], said, 0.0, render.load_cast(assets), layout)
    want = Image.open(tmp_path / name).convert("RGB").resize(got.size)
    worst = max(high for _, high in ImageChops.difference(got, want).getextrema())
    average = sum(i * n for i, n in enumerate(ImageChops.difference(got, want).convert("L").histogram())) / (960 * 540)
    assert average < 1 and worst < 120  # JPEG にした分の差だけ


def test_face_follows_the_scene(tmp_path):
    (tmp_path / "normal_open_closed.png").write_bytes(picture())
    (tmp_path / "sad_open_closed.png").write_bytes(picture())
    assert character.still_of(tmp_path, "sad").name == "sad_open_closed.png"
    assert character.still_of(tmp_path, "happy").name == "normal_open_closed.png"  # その表情がなければ、ふつう


def test_frame_refuses_what_is_not_in_the_video(held):
    c, _, vid, _ = held
    assert shot(c, 999).status_code == 404
    assert "場面が見つかりません" in shot(c, vid, scene="race99").json()["detail"]
    assert shot(c, vid, speaker="だれか").status_code == 409
    assert shot(c, vid, text="あ" * 81).status_code == 422
