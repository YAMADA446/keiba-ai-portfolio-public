"""動画の設定：読み方、素材の取り込み、レイアウト（ADR 0021）。本物の VOICEVOX・ffmpeg は呼ばない。"""

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from app import models
from app.services import day_plans, video_assets, videos
from app.video import bgm, character, reading, render
from app.video.cards import CREDIT, Card
from app.video.layout import STANDARD, BadLayout, Layout, contrast, read, rgb
from app.video.script import MAX_CHARS
from PIL import Image, ImageChops
from test_video import claim_script, locked_plan, script_for, silence

FULL = Card("race1", "見出し", ["あ" * 200] * 3 + ["い" * 60] * 4)  # 表がいっぱいになる場面


@pytest.fixture
def studio(env, tmp_path, monkeypatch):
    c, _ = env
    for name in ("VIDEO_DIR", "ASSET_DIR", "ASSET_UPLOAD_DIR"):
        (tmp_path / name).mkdir()
        monkeypatch.setenv(name, str(tmp_path / name))
    return c, tmp_path / "ASSET_DIR", tmp_path / "ASSET_UPLOAD_DIR"


def picture(size=(400, 800), color=(0, 200, 0, 255), kind="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGBA" if kind != "JPEG" else "RGB", size, color[: 4 if kind != "JPEG" else 3]).save(out, kind)
    return out.getvalue()


def archive(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return out.getvalue()


def put(c, path: str, data: bytes, **params):
    headers = {"Content-Type": "application/octet-stream"}
    return c.put(f"/api/video-assets/{path}", content=data, headers=headers, params=params)


# ---- 読み方


def test_reading_changes_only_registered_words():
    known = {"3連単": "サンレンタン", "連": "レン", "AI": "エーアイ", "3番": "サンバン", "R1": "アールイチ"}
    assert reading.apply("3連単は3番なのだ", known) == "サンレンタンはサンバンなのだ"  # 長い言葉が先
    assert reading.apply("３連単とＡＩ", known) == "サンレンタンとエーアイ"  # 全角の英数字も同じ言葉
    # 数字や英字の途中には当てない
    assert reading.apply("13番、1,003番、MAIN、R12、R1", known) == "13番、1,003番、MAIN、R12、アールイチ"
    assert reading.apply("そのまま！", {}) == "そのまま！"
    # 置き換えた所に、ほかの言葉を重ねて当てない
    assert reading.apply("甲", {"甲": "コウ", "コウ": "ダメ"}) == "コウ"


@pytest.mark.parametrize(
    "word, kana, message",
    [
        ("", "ア", "言葉"),
        ("3", "ゴ", "数字だけ"),
        ("1,200", "ア", "数字だけ"),
        ("中山", "nakayama", "ひらがな"),
        ("中山", "", "ひらがな"),
    ],
)
def test_bad_readings_are_refused(word, kana, message):
    with pytest.raises(reading.BadReading, match=message):
        reading.clean(word, kana)


def test_readings_can_be_managed(studio):
    c, *_ = studio
    made = c.post("/api/video-readings", json={"word": " ３連単 ", "reading": "さんれんたん"}).json()
    assert (made["word"], made["reading"]) == ("3連単", "サンレンタン")
    again = c.post("/api/video-readings", json={"word": "3連単", "reading": "ア"})
    assert again.status_code == 409 and "もう登録" in again.json()["detail"]
    assert c.post("/api/video-readings", json={"word": "7", "reading": "ナナ"}).status_code == 422
    url = f"/api/video-readings/{made['id']}"
    assert c.put(url, json={"word": "3連単", "reading": "さんれん"}).json()["reading"] == "サンレン"
    assert [x["word"] for x in c.get("/api/video-readings").json()] == ["3連単"]
    assert c.delete(url).status_code == 200 and c.get("/api/video-readings").json() == []
    assert c.delete(url).status_code == 404


def test_listening_uses_the_same_voice_and_readings_as_the_video(studio, monkeypatch):
    c, assets, _ = studio
    (assets / "四国めたん").mkdir()
    (assets / "四国めたん" / "character.json").write_text(json.dumps({"voice": {"speaker": 2, "speedScale": 1.3}}))
    c.post("/api/video-readings", json={"word": "中山", "reading": "なかやま"})
    asked = []
    monkeypatch.setattr(render, "synthesize", lambda text, **k: asked.append((text, k)) or b"RIFF")
    r = c.post("/api/video-readings/speak", json={"text": "中山なのだ", "speaker": "metan"})
    assert r.content == b"RIFF" and r.headers["content-type"] == "audio/wav"
    assert asked == [("ナカヤマなのだ", {"speaker": 2, "style": {"speaker": 2, "speedScale": 1.3}})]

    def stopped(*_, **__):
        raise render.RenderError("止まっています")

    monkeypatch.setattr(render, "synthesize", stopped)
    r = c.post("/api/video-readings/speak", json={"text": "中山"})
    assert r.status_code == 409 and "VOICEVOX を起動" in r.json()["detail"]


def test_candidates_are_unregistered_words_in_order_of_count():
    lines = ["架空山の３連単とＡＩなのだ", "架空山は3連単、七々星とカケル", "山と13番はAIが見る"]
    found = reading.candidates(lines, {"3連単": "サンレンタン"})
    # 漢字1文字・カタカナ・数字と、登録した言葉は拾わない。全角の英字は半角と同じ言葉
    assert [(x["word"], x["count"]) for x in found] == [("架空山", 2), ("AI", 2), ("七々星", 1)]
    assert found[1]["example"] == "架空山の３連単とＡＩなのだ"  # セリフは、書いてあるまま
    assert reading.candidates(["甲" * (reading.MAX_WORD + 1)], {}) == []  # 長すぎて登録できない


def test_candidates_come_from_recent_scripts(studio):
    c, *_ = studio
    assert c.get("/api/video-readings/candidates").json() == {"videos": 0, "words": []}
    pid = locked_plan(c)
    with models.Session.begin() as s:
        row = lambda script: models.VideoRow(plan_id=pid, provider="claude", script=script)  # noqa: E731
        s.add(row({"scenes": {"opening": ["古川原なのだ"]}}))  # 11本前なので見ない
        s.flush()
        s.add(row({"scenes": {"opening": ["昔話なのだ"]}}))  # 昔の、1人の台本の形
        s.flush()
        for _ in range(9):
            s.add(row({"scenes": {"opening": [{"speaker": "四国めたん", "text": "架空山よ"}]}}))
        s.flush()
        s.add(row(None))  # 台本を待っている動画は数えない
    found = c.get("/api/video-readings/candidates").json()
    assert found["videos"] == 10
    assert [(x["word"], x["count"]) for x in found["words"]] == [("架空山", 9), ("昔話", 1)]
    c.post("/api/video-readings", json={"word": "架空山", "reading": "かくうざん"})
    assert [x["word"] for x in c.get("/api/video-readings/candidates").json()["words"]] == ["昔話"]


def test_guess_shows_how_voicevox_reads_the_words(studio, monkeypatch):
    c, *_ = studio
    asked = []

    def engine(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.path, request.url.params["text"]))
        phrases = [{"moras": [{"text": "カ"}, {"text": "ク"}]}, {"moras": [{"text": "ウ"}]}]
        return httpx.Response(200, json={"accent_phrases": phrases})

    client = httpx.Client(transport=httpx.MockTransport(engine), base_url="http://voicevox")
    assert render.guess(["架空"], client) == {"架空": "カクウ"}
    assert asked == [("/audio_query", "架空")]  # 声は作らない

    def stopped(_):
        raise render.RenderError("止まっています")

    monkeypatch.setattr(render, "guess", stopped)
    r = c.post("/api/video-readings/guess", json={"words": ["架空"]})
    assert r.status_code == 409 and "VOICEVOX を起動" in r.json()["detail"]
    assert c.post("/api/video-readings/guess", json={"words": ["架空"] * 21}).status_code == 422


# ---- レイアウト


def test_standard_layout_is_the_look_before_layouts():
    assert (STANDARD.table_left, STANDARD.table_height, STANDARD.line) == (545, 640, 78)
    assert STANDARD.left == "四国めたん" and STANDARD.speaker_color("ずんだもん") == (32, 92, 40)


@pytest.mark.parametrize("width", [600, 830, 1000])
@pytest.mark.parametrize("size", [40, 58, 72])
@pytest.mark.parametrize("pose_width", [300, 1600])
@pytest.mark.parametrize("with_picture", [False, True])
def test_nothing_overlaps_in_any_layout(width, size, pose_width, with_picture):
    """いちばん端の値でも、表・立ち絵・字幕・見出しは重ならない。"""
    layout = Layout(table_width=width, table_size=64, subtitle_size=size, left="ずんだもん")
    photo = Image.new("RGB", (1920, 1080), (90, 40, 40)) if with_picture else None
    pose = Image.new("RGBA", (pose_width, 800), (0, 255, 0, 255))
    base = render.background(FULL, layout, photo)
    img = render.slide(FULL, "あ" * MAX_CHARS, pose, "ずんだもん", pose, layout, photo)
    head = (0, 0, 1920, 140)
    table = (layout.table_left - 10, 140, layout.table_left + width + 10, 170 + layout.table_height)
    for area in (head, table):
        assert ImageChops.difference(img.crop(area), base.crop(area)).getbbox() is None
    rows = render.subtitle_rows("あ" * MAX_CHARS, layout)[1]
    assert "".join(rows) == "あ" * MAX_CHARS  # 字幕は途中で切らない


def test_people_can_be_swapped_and_hidden():
    zunda, metan = (Image.new("RGBA", (400, 800), c) for c in ((0, 255, 0, 255), (255, 0, 0, 255)))
    card = Card("race1", "見出し", ["短い"])
    img = render.slide(card, "字幕", zunda, "ずんだもん", metan, Layout(left="ずんだもん"))
    assert img.getpixel((100, 400)) == (0, 255, 0) and img.getpixel((1800, 400)) == (255, 0, 0)
    img = render.slide(card, "字幕", zunda, "ずんだもん", metan, Layout(characters=False))
    assert img.getpixel((100, 400)) == img.getpixel((1800, 400)) == rgb(STANDARD.background_color)


def test_unreadable_or_unknown_settings_are_refused():
    assert contrast((255, 255, 255), (0, 0, 0)) == pytest.approx(21)
    for settings, message in (
        ({"header_color": "#ffff00"}, "見出しの帯の色：白い文字が読みにくい"),
        ({"background_color": "#202020"}, "背景の色：黒い文字が読みにくい"),
        ({"metan_color": "red"}, "四国めたんの字幕の色：使えない値"),
        ({"table_width": 1200}, "表の幅：大きすぎます"),
        ({"credit": False}, "使えない値"),  # クレジットを消す設定はない
    ):
        with pytest.raises(BadLayout, match=message):
            read(settings)


def test_layouts_can_be_managed(studio):
    c, *_ = studio
    (standard,) = c.get("/api/video-layouts").json()
    assert standard["id"] is None and standard["active"] and standard["name"] == "標準"
    settings = {**standard["settings"], "table_width": 700}
    made = c.post("/api/video-layouts", json={"name": "広め", "settings": settings}).json()["id"]
    for name in ("広め", "標準"):
        assert c.post("/api/video-layouts", json={"name": name, "settings": settings}).status_code == 409
    assert c.post("/api/video-layouts", json={"name": " ", "settings": settings}).status_code == 422
    # 作っただけでは使わない。選ぶと1つだけが使用中になる
    assert [x["active"] for x in c.get("/api/video-layouts").json()] == [True, False]
    assert c.post("/api/video-layouts/use", json={"id": made}).status_code == 200
    assert [x["active"] for x in c.get("/api/video-layouts").json()] == [False, True]
    assert c.post("/api/video-layouts/use", json={"id": 99}).status_code == 404
    assert [x["active"] for x in c.get("/api/video-layouts").json()] == [False, True]
    bad = c.put(f"/api/video-layouts/{made}", json={"name": "広め", "settings": {**settings, "panel": 5}})
    assert bad.status_code == 422 and "小さすぎます" in bad.json()["detail"]
    assert c.put(f"/api/video-layouts/{made}", json={"name": "新", "settings": settings}).status_code == 200
    # 使っているものを消すと、標準に戻る
    assert c.delete(f"/api/video-layouts/{made}").status_code == 200
    assert [x["active"] for x in c.get("/api/video-layouts").json()] == [True]


def test_preview_is_drawn_without_saving(studio):
    c, *_ = studio
    r = c.post("/api/video-layouts/preview", json={"header_color": "#123456"})
    img = Image.open(io.BytesIO(r.content))
    assert img.size == (960, 540) and abs(img.getpixel((5, 5))[2] - 0x56) < 12
    assert len(c.get("/api/video-layouts").json()) == 1
    assert c.post("/api/video-layouts/preview", json={"header_color": "#ffffff"}).status_code == 422


# ---- 素材


def test_imported_character_wins_and_the_folder_is_untouched(studio):
    c, assets, uploads = studio
    placed = assets / "ずんだもん"
    placed.mkdir()
    (placed / "normal_open_closed.png").write_bytes(picture(color=(255, 0, 0, 255)))
    info = {"credit": "置いた作者", "voice": {"speaker": 3, "speedScale": 1.1}, "moods": ["normal"]}
    (placed / "character.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in placed.iterdir()}

    r = put(c, "characters/zundamon", picture(), credit="取り込んだ作者")
    assert r.status_code == 200, r.text
    assert r.json()["characters"][0] | {"version": ""} == {
        "name": "ずんだもん",
        "source": "取り込み",
        "version": "",
        "poses": 1,
        "all_poses": 18,
        "credit": "取り込んだ作者",
    }
    chara = render.load_cast(assets, uploads)["ずんだもん"]
    assert chara.pose("happy", "closed", "open").getpixel((0, 0)) == (0, 200, 0, 255)
    assert chara.voice == info["voice"]  # 絵を替えても、声は変えない
    assert render.character_credit(assets, uploads) == "取り込んだ作者"
    # 表記を書かなければ、前の絵の作者を載せない（別の人の絵なので）
    assert put(c, "characters/zundamon", picture()).json()["characters"][0]["credit"] == ""
    # 外すと、フォルダの素材に戻る
    back = c.delete("/api/video-assets/characters/zundamon").json()["characters"][0]
    assert back["source"] == "フォルダ" and back["credit"] == "置いた作者"
    assert before == {p.name: p.read_bytes() for p in placed.iterdir()}


def test_zip_of_poses_moves_the_mouth(studio):
    c, assets, uploads = studio
    files = {f"素材/{name}": picture() for name in video_assets.POSES}
    info = {"credit": "架空の作者", "voice": {"speaker": 99}, "moods": ["../外"]}
    files |= {
        "素材/character.json": json.dumps(info).encode(),
        "__MACOSX/素材/normal_open_closed.png": b"x",
        "../../evil.png": picture(),
        "素材/メモ.txt": b"x",
    }
    r = put(c, "characters/metan", archive(files))
    assert r.status_code == 200, r.text
    assert r.json()["characters"][1]["poses"] == 18 and r.json()["characters"][1]["credit"] == "架空の作者"
    chara = render.load_cast(assets, uploads)["四国めたん"]
    assert chara.animated and chara.voice == {}  # ZIP の声の設定は使わない（クレジットと食い違うため）
    assert {m for m, *_ in chara.images} == {"normal", "happy", "sad"}
    kept = {p.relative_to(uploads).as_posix() for p in uploads.rglob("*") if p.is_file()}
    assert kept == {f"四国めたん/{x}" for x in (*video_assets.POSES, "character.json", "credit.txt")}


@pytest.mark.parametrize(
    "data, message",
    [
        (b"<svg></svg>", "読めません"),
        (picture()[:100], "読めません"),
        (archive({"a.txt": b"x"}), "差分の絵がありません"),
        (archive({"happy_open_open.png": picture()}), "normal_open_closed.png"),
        (archive({"a/normal_open_closed.png": picture(), "b/normal_open_closed.png": picture()}), "2つあります"),
        (archive({"normal_open_closed.png": picture(), "sad_open_open.png": picture((10, 10))}), "大きさがそろって"),
        (archive({"normal_open_closed.png": b"x"}), "読めません"),
        (archive({f"{i}.txt": b"" for i in range(201)}), "多すぎます"),
    ],
)
def test_bad_character_keeps_the_one_before(studio, data, message):
    c, _, uploads = studio
    put(c, "characters/zundamon", picture(), credit="前の作者")
    r = put(c, "characters/zundamon", data)
    assert r.status_code == 422 and message in r.json()["detail"]
    assert c.get("/api/video-assets").json()["characters"][0]["credit"] == "前の作者"
    assert [p.name for p in uploads.iterdir()] == ["ずんだもん"]  # 書きかけを残さない


def test_failed_swap_keeps_the_character_before(studio, monkeypatch):
    c, _, uploads = studio
    put(c, "characters/zundamon", picture(), credit="前の作者")
    rename = Path.rename

    def fail(self, target):
        if self.name == "new":
            raise OSError("空きがない")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="空き"):
        video_assets.save_character("ずんだもん", picture())
    assert render.credit_of(uploads / "ずんだもん") == "前の作者"


def test_tall_image_is_shrunk(studio):
    c, _, uploads = studio
    assert put(c, "characters/zundamon", picture((1000, 3000))).status_code == 200
    with Image.open(uploads / "ずんだもん" / "normal_open_closed.png") as image:
        assert image.size == (500, 1500)


def test_too_big_images_are_refused(studio, monkeypatch):
    c, *_ = studio
    monkeypatch.setattr(video_assets, "MAX_PIXELS", 400 * 800 - 1)
    assert "縦横が大きすぎ" in put(c, "characters/zundamon", picture()).json()["detail"]
    zipped = archive({"normal_open_closed.png": picture()})
    assert put(c, "characters/zundamon", zipped).status_code == 422
    monkeypatch.setattr(video_assets, "MAX_IMAGE_BYTES", 10)
    assert "大きすぎます" in put(c, "characters/zundamon", zipped).json()["detail"]
    monkeypatch.setattr(video_assets, "MAX_BYTES", 10)
    assert put(c, "background", picture()).status_code == 413


def test_bgm_is_checked_and_chosen_by_kind(studio, monkeypatch):
    c, assets, uploads = studio
    (assets / "BGM").mkdir()
    (assets / "BGM" / "win.mp3").write_bytes(b"ID3placed")
    (assets / "BGM" / "credit.txt").write_text("置いた曲の作者")
    asked = []
    monkeypatch.setattr(render, "run_ffmpeg", lambda cmd, **_: asked.append(cmd))
    r = put(c, "bgm/win", silence())
    assert [x["source"] for x in r.json()["bgm"]] == ["なし", "取り込み", "なし"]
    # 曲のふりをした再生リストから、通信や、ほかのファイルを読ませない
    assert "-f wav" in " ".join(asked[0]) and "-protocol_whitelist file" in " ".join(asked[0])
    assert r.json()["bgm_credits"] == []  # 置いた曲を使わないので、その作者は載せない
    r = c.put("/api/video-assets/bgm-credit", json={"text": "曲A 作者A\n\n曲B"})
    assert r.json()["bgm_credits"] == ["曲A 作者A", "曲B"]
    # 形の違う曲に替えても、前の曲を残さない
    put(c, "bgm/win", b"ID3new")
    assert bgm.find(assets, uploads)["win"].name == "win.mp3" and not (uploads / "BGM" / "win.wav").exists()
    assert c.get("/api/video-assets/bgm/win").content == b"ID3new"
    r = c.delete("/api/video-assets/bgm/win").json()
    assert r["bgm"][1]["source"] == "フォルダ" and r["bgm_credits"] == ["置いた曲の作者"]
    assert "読めません" in put(c, "bgm/win", b"#EXTM3U\nhttp://example.com/a.mp3").json()["detail"]

    def broken(*_, **__):
        raise render.RenderError("壊れています")

    monkeypatch.setattr(render, "run_ffmpeg", broken)
    assert put(c, "bgm/lose", silence()).status_code == 422
    assert c.get("/api/video-assets/bgm/lose").status_code == 404


def test_background_fills_the_screen_and_table_stays_readable(studio):
    c, _, uploads = studio
    r = put(c, "background", picture((500, 500), (10, 10, 10, 255), "JPEG"), credit="写真の作者")
    assert r.json()["background"]["source"] == "取り込み" and r.json()["background"]["credit"] == "写真の作者"
    photo = render.load_background(uploads)
    assert photo.size == (1920, 1080)
    img = render.background(Card("race1", "見出し", ["短い"]), picture=photo)
    assert max(img.getpixel((100, 600))) < 30  # 画像が出ている
    assert min(img.getpixel((STANDARD.table_left + 800, 200))) > 200  # 表の下は白い板
    plain = render.background(Card("race1", "見出し", ["短い"]), Layout(use_background=False), photo)
    assert plain.getpixel((100, 600)) == rgb(STANDARD.background_color)
    assert c.delete("/api/video-assets/background").json()["background"]["source"] == "なし"


def test_assets_are_not_changed_while_making_a_video(studio):
    c, *_ = studio
    with models.Session.begin() as s:
        s.add(models.Job(kind="video", payload={"video_id": 1}))
    r = put(c, "characters/zundamon", picture())
    assert r.status_code == 409 and "動画を作っています" in r.json()["detail"]
    assert c.delete("/api/video-assets/background").status_code == 409


def test_unknown_names_do_not_reach_the_disk(studio):
    c, _, uploads = studio
    assert put(c, "characters/..%2F外", picture()).status_code in (404, 422)
    assert put(c, "bgm/other", silence()).status_code == 422
    assert list(uploads.iterdir()) == []


# ---- 動画に効く


def test_video_is_made_with_the_settings_of_that_time(studio, monkeypatch):
    c, *_ = studio
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    # 台本ができた後で決めた読み方・レイアウト・素材も使う
    c.post("/api/video-readings", json={"word": "なのだ", "reading": "ナノダヨ"})
    made = c.post("/api/video-layouts", json={"name": "濃い帯", "settings": {"header_color": "#101010"}}).json()["id"]
    c.post("/api/video-layouts/use", json={"id": made})
    with models.Session.begin() as s:  # 動画の仕事が待っている間は変えられないので、いったん止める
        (waiting,) = day_plans.pending(s, ["video"])
        waiting.status = "失敗"
    assert put(c, "background", picture((1920, 1080)), credit="背景の作者").status_code == 200

    said, looks = [], []
    draw = render.background
    monkeypatch.setattr(render, "synthesize", lambda text, **_: said.append(text) or silence())
    monkeypatch.setattr(render, "background", lambda *a: looks.append(a[1:]) or draw(*a))
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)

    assert any("ナノダヨ" in x for x in said) and not any("なのだ" in x for x in said)
    assert all(layout.header_color == "#101010" and photo.size == (1920, 1080) for layout, photo in looks)
    item = c.get(f"/api/videos/{vid}").json()
    assert item["layout"] == "濃い帯" and "なのだ" in str(item["script"])  # 台本（字幕）は変えない
    assert "背景：背景の作者" in item["description"] and CREDIT in item["description"]


def test_voice_of_ignores_odd_settings(tmp_path):
    assert character.voice_of(tmp_path) == {}
    (tmp_path / "character.json").write_text('{"voice": "速く"}')
    assert character.voice_of(tmp_path) == {}
