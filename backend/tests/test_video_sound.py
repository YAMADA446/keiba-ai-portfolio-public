"""動画の声と BGM の調整（ADR 0023）。本物の VOICEVOX は呼ばない。"""

import io
import json
import shutil
import wave

import pytest
from app import models
from app.services import videos
from app.video import bgm, render, sound
from app.video.sound import STANDARD, BadSound, Sound, Voice, read
from test_video import claim_script, locked_plan, script_for, silence
from test_video_settings import studio  # noqa: F401  フィクスチャ

PLACED = {"speaker": 3, "speedScale": 1.1, "intonationScale": 1.1}


def test_standard_is_the_sound_before_this_setting():
    assert (STANDARD.gap, STANDARD.bgm_volume) == (0.35, 15) and render.GAP == 0.35
    assert STANDARD.style("ずんだもん", PLACED) == PLACED and STANDARD.style("四国めたん", {}) == {}


def test_chosen_voice_wins_but_the_speaker_number_stays():
    chosen = Sound(zundamon=Voice(speed=130, pitch=-5, intonation=90, volume=80))
    assert chosen.style("ずんだもん", PLACED) == {
        "speaker": 3,
        "speedScale": 1.3,
        "pitchScale": -0.05,
        "intonationScale": 0.9,
        "volumeScale": 0.8,
    }
    assert chosen.style("四国めたん", {"speaker": 2}) == {"speaker": 2}


def test_sliders_start_from_the_character_file():
    assert sound.voice_from(PLACED) == Voice(speed=110, intonation=110)
    # 範囲の外は端の値、読めない値はふつうの声
    odd = {"speedScale": 9, "pitchScale": -1, "intonationScale": "強く", "volumeScale": float("nan")}
    assert sound.voice_from(odd) == Voice(speed=160, pitch=-10)


@pytest.mark.parametrize(
    "settings, message",
    [
        ({"zundamon": {"speed": 161}}, "ずんだもんの速さ：大きすぎます"),
        ({"metan": {"pitch": -11}}, "四国めたんの声の高さ：小さすぎます"),
        ({"gap_ms": 99}, "セリフの間：小さすぎます"),
        ({"bgm_volume": 41}, "BGMの大きさ：大きすぎます"),
        ({"bgm_volume": "大"}, "BGMの大きさ：使えない値"),
        ({"zundamon": {"speaker": 2}}, "使えない値"),  # だれの声かは変えられない（クレジットと食い違う）
    ],
)
def test_out_of_range_is_refused(settings, message):
    with pytest.raises(BadSound, match=message):
        read(settings)


def test_sound_can_be_saved_and_reset(studio):  # noqa: F811
    c, assets, _ = studio
    (assets / "ずんだもん").mkdir()
    (assets / "ずんだもん" / "character.json").write_text(json.dumps({"voice": PLACED}))
    first = c.get("/api/video-sound").json()
    assert first["saved"] is False and first["settings"] == first["standard"]
    assert first["settings"]["zundamon"] == {"speed": 110, "pitch": 0, "intonation": 110, "volume": 100}
    assert first["settings"]["metan"]["speed"] == 100

    settings = {**first["settings"], "gap_ms": 500, "bgm_volume": 0}
    for _ in range(2):  # 2回目は上書き
        assert c.put("/api/video-sound", json=settings).status_code == 200
    after = c.get("/api/video-sound").json()
    assert after == {"settings": settings, "standard": first["standard"], "saved": True}
    bad = c.put("/api/video-sound", json={**settings, "gap_ms": 5000})
    assert bad.status_code == 422 and "セリフの間" in bad.json()["detail"]
    assert c.get("/api/video-sound").json() == after  # だめな値では、前の設定を変えない
    for _ in range(2):  # もう標準でも、失敗にしない
        assert c.delete("/api/video-sound").status_code == 200
    assert c.get("/api/video-sound").json() == first


def test_listening_uses_the_saved_voice(studio, monkeypatch):  # noqa: F811
    c, *_ = studio
    c.put("/api/video-sound", json={"metan": {"speed": 120}})
    asked = []
    monkeypatch.setattr(render, "synthesize", lambda text, speaker, style: asked.append((speaker, style)) or b"RIFF")
    c.post("/api/video-readings/speak", json={"text": "架空なのだ", "speaker": "metan"})
    c.post("/api/video-readings/speak", json={"text": "架空なのだ", "speaker": "zundamon"})
    assert asked[0][0] == 2 and asked[0][1]["speedScale"] == 1.2
    assert asked[1] == (3, {})


def test_sample_uses_unsaved_values(studio, monkeypatch):  # noqa: F811
    c, *_ = studio
    styles, commands = [], []
    monkeypatch.setattr(render, "synthesize", lambda text, speaker, style: styles.append(style) or silence())
    monkeypatch.setattr(render, "_run", commands.append)
    r = c.post("/api/video-sound/preview", json={"settings": {"gap_ms": 500, "zundamon": {"speed": 130}}})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(r.content)) as f:
        assert f.getnframes() / f.getframerate() == pytest.approx(3 * 1.5)  # セリフ3つと、間3つ
    assert [s.get("speedScale") for s in styles] == [1.3, None, 1.3]
    assert commands == []  # 曲がないので、声だけ
    assert c.get("/api/video-sound").json()["saved"] is False
    assert c.post("/api/video-sound/preview", json={"settings": {"gap_ms": 1}}).status_code == 422

    def stopped(*_, **__):
        raise render.VoicevoxError("止まっています")

    monkeypatch.setattr(render, "synthesize", stopped)
    r = c.post("/api/video-sound/preview", json={"settings": {}})
    assert r.status_code == 409 and "VOICEVOX を起動" in r.json()["detail"]


def loudest(wav: bytes) -> int:
    with wave.open(io.BytesIO(wav)) as f:
        raw = f.readframes(f.getnframes())
    return max(abs(int.from_bytes(raw[i : i + 2], "little", signed=True)) for i in range(0, len(raw), 2))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg がない環境")
def test_bgm_gets_louder_with_the_setting(tmp_path):
    song = tmp_path / "normal.wav"
    render._run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(song)])
    talk = [("ずんだもん", "架空なのだ"), ("四国めたん", "そうね")]
    quiet, loud, off = (
        loudest(render.sample(talk, lambda *_: silence(), Sound(bgm_volume=v), song)) for v in (10, 40, 0)
    )
    assert off == 0 and quiet > 0 and loud / quiet == pytest.approx(4, rel=0.05)


def test_video_is_made_with_the_saved_sound(studio, monkeypatch):  # noqa: F811
    c, assets, _ = studio
    (assets / "BGM").mkdir()
    (assets / "BGM" / "normal.mp3").write_bytes(b"x")
    (assets / "BGM" / "credit.txt").write_text("架空の作曲者")
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    styles, commands = [], []
    monkeypatch.setattr(render, "synthesize", lambda text, speaker, style: styles.append(style) or silence())
    monkeypatch.setattr(render, "_run", lambda cmd: commands.append(" ".join(cmd)) or open(cmd[-1], "wb").close())

    videos.make(vid, lambda _: None)
    before = c.get(f"/api/videos/{vid}").json()
    assert any("volume=0.15[b]" in x for x in commands) and "BGM：架空の作曲者" in before["description"]

    spoken, styles[:] = len(styles), []
    c.put("/api/video-sound", json={"zundamon": {"speed": 130}, "gap_ms": 1350, "bgm_volume": 30})
    videos.make(vid, lambda _: None)
    after = c.get(f"/api/videos/{vid}").json()
    assert {"speedScale": 1.3, "pitchScale": 0.0, "intonationScale": 1.0, "volumeScale": 1.0} in styles
    assert after["duration"] == pytest.approx(before["duration"] + spoken, abs=0.1)  # 間を1秒ずつ延ばした
    assert any("apad=pad_dur=1.35" in x for x in commands) and any("volume=0.3[b]" in x for x in commands)

    commands.clear()
    c.put("/api/video-sound", json={"bgm_volume": 0})
    videos.make(vid, lambda _: None)
    assert not any("amix" in x for x in commands)
    assert "BGM" not in c.get(f"/api/videos/{vid}").json()["description"]  # 流さない曲の作者は載せない


def test_one_bgm_mix_for_the_sample_and_the_video(tmp_path):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "o"
    picked = [
        cmd[cmd.index("-filter_complex") + 1]
        for cmd in (bgm.sample_command(a, b, out, 20), bgm.mix_command(a, b, out, 20))
    ]
    assert picked[0] == picked[1]
