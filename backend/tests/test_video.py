"""1日の予想を解説する動画（ADR 0011）。本物のAI・VOICEVOX・YouTube は呼ばない。"""

import io
import itertools
import shutil
import wave

import httpx
import pytest
from app import models
from app.llm import revise
from app.llm.prompts import AIError
from app.services import ai_queue, day_plans, prompt_store, videos
from app.video import character, render
from app.video.cards import CREDIT, NOTICE, Card, RaceFacts, RaceResult, cards, japanese_date
from app.video.script import (
    BANNED,
    MAX_CHARS,
    NEVER,
    SYSTEM,
    UNLESS_IN_DATA,
    ScriptOut,
    problems,
    read_script,
    script_input,
    speakable,
)
from sqlalchemy import update
from test_day import add, start, to_done


def facts(**k) -> RaceFacts:
    base = dict(
        key="20991206_中山1R",
        venue="中山",
        number=1,
        name="架空ステークス",
        marks={"◎": [(3, "カクウボシ")], "○": [(5, "ユメノミチ")], "△": [(1, "アオ"), (2, "シロ")]},
        reasons={3: "距離が合う", 5: ""},
        umaban=frozenset(range(1, 13)),
        tickets=["3連単 1着ながし 軸 3 ／ 相手 1,2,5（6点）"],
        points=6,
        amount=600,
    )
    return RaceFacts(**{**base, **k})


WIN5 = {"legs": [["中山", 11], ["阪神", 11]], "picks": [[3, 4], [7]], "points": 2, "amount": 200, "skip": False}


def z(text: str) -> dict:
    """ずんだもん（ボケ）のセリフ。"""
    return {"speaker": "ずんだもん", "text": text}


def m(text: str) -> dict:
    """四国めたん（ツッコミ）のセリフ。"""
    return {"speaker": "四国めたん", "text": text}


def script_for(found: list[Card], **lines) -> dict:
    """2人の掛け合いの台本。lines で場面のセリフを差し替える（文字列はずんだもんのセリフ）。"""
    default = lambda c: [z(f"{c.heading}の話なのだ"), m("落ち着いて聞きなさい")]  # noqa: E731
    return {
        "title": "2099年12月6日の予想なのだ",
        "scenes": [
            {
                "id": c.id,
                "lines": [z(x) if isinstance(x, str) else x for x in lines[c.id]] if c.id in lines else default(c),
            }
            for c in found
        ],
    }


# ---- 場面（プログラムが作る）


def test_cards_are_made_from_records_only():
    found = cards("2099-12-06", "大穴狙い", ["3連単", "WIN5"], [facts(), facts(number=2)], WIN5, 1400)
    assert [c.id for c in found] == ["opening", "race1", "race2", "win5", "closing"]
    race = found[1]
    assert race.heading == "中山1R 架空ステークス"
    assert race.lines[0] == "◎ 3 カクウボシ" and "△ 1 アオ、2 シロ" in race.lines
    assert "6点 600円" in race.lines and "3番の採点理由：距離が合う" in race.facts
    assert "5番の採点理由" not in race.facts  # 理由が空なら材料に入れない
    assert found[3].lines[:2] == ["中山11R：3・4", "阪神11R：7"] and found[3].umaban == {3, 4, 7}
    # 最後の場面は、注意とクレジット
    assert found[-1].lines == [*NOTICE, CREDIT]


def test_every_ticket_is_shown_by_switching_pages():
    tickets = [f"3連単 通常 1→2→{n}（1点）" for n in range(3, 16)]
    race = cards("2099-12-06", "大穴狙い", ["3連単"], [facts(tickets=tickets, points=13, amount=1300)], None, 1300)[1]
    assert all(f"買い目：{t}" in race.lines and t in race.facts for t in tickets)
    assert not any("ほか" in line for line in race.lines)
    for count in (1, 2, 3, 4, 8):  # セリフの数が少なくても、全部の買い目をどこかで出す
        pages = [race.page(i, count).lines for i in range(count)]
        assert all(sum(t in "".join(page) for page in pages) for t in tickets), count
        assert all("13点 1,300円" in page for page in pages)
    pages = [race.page(i, 8).lines for i in range(8)]
    assert pages[0][0] == "◎ 3 カクウボシ" and [p[0] for p in pages[2::2]] == ["買い目 1/3", "買い目 2/3", "買い目 3/3"]
    opening = cards("2099-12-06", "大穴狙い", ["3連単"], [], None, 0)[0]
    assert opening.page(1, 2) is opening  # 買い目のない場面は変えない


def test_note_of_the_lock_is_told_in_the_opening():
    opening = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600, note=("当初の予算：5,000円",))[0]
    assert "当初の予算：5,000円" in opening.lines and "当初の予算：5,000円" in opening.facts


@pytest.mark.parametrize("text", ["1番人気が危ないため", "オ ッ ズが動いたため"])
def test_note_with_popularity_never_reaches_the_script(text):
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600, note=("当初の予算：5,000円", text))
    assert all(text not in c.facts and text not in c.lines for c in found)
    assert "当初の予算：5,000円" in found[0].lines


def test_win5_scene_only_when_bought():
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], {**WIN5, "skip": True}, 600)
    assert [c.id for c in found] == ["opening", "race1", "closing"]


# ---- 台本の検査（AIの回答）


def test_good_script_passes_and_title_is_cleaned():
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    data = script_for(found, race1=["3番カクウボシが本命なのだ"])
    out = read_script(found, {**data, "title": "<予想>なのだ"})
    assert out.title == "＜予想＞なのだ"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["scenes"].reverse(), "場面の並び"),
        (lambda d: d["scenes"][1]["lines"].append(z("13番もいいのだ")), "ない馬番"),
        (lambda d: d["scenes"][1]["lines"].append(z("3番は必ず当たるのだ")), "必ず当た"),
        (lambda d: d["scenes"][0]["lines"].append(z("儲かるのだ")), "儲か"),
        (lambda d: d["scenes"][0]["lines"].append(z("詳しくは https://example.com")), "http"),
        (lambda d: d["scenes"][0]["lines"].append(z("あ" * (MAX_CHARS + 1))), "文字"),
        (lambda d: d.update(title=""), "題名"),
        (lambda d: d.update(title="2099年12月7日の予想"), "題名に、材料にない数字"),
        (lambda d: d["scenes"][1]["lines"].append(z("3番は13勝もしているのだ")), "材料にない数字"),
        (lambda d: d["scenes"][1]["lines"].append(z("3番は単勝で狙うのだ")), "単勝"),
        (lambda d: d["scenes"][1]["lines"].append(z("3番は3番人気なのだ")), "人気"),
        (lambda d: d["scenes"][1]["lines"].append(z("3番は6倍なのだ")), "倍"),
    ],
)
def test_bad_script_is_rejected(change, message):
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    data = script_for(found)
    change(data)
    with pytest.raises(AIError, match=message):
        read_script(found, data)


def test_record_is_not_restated_as_a_new_claim():
    """「1戦5着」の馬を「5着以下が一度もない」と話した台本があった。数字が材料にあっても通さない。"""
    race = facts(reasons={3: "6戦1勝・2着3回・3着1回（重は1戦5着）。4戦連続5着以内"})
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600)
    read_script(found, script_for(found, race1=["4戦連続で5着以内なのだ"]))
    for line in ("6戦して５着以下がないのだ", "負けたことが一度もないのだ"):
        with pytest.raises(AIError, match="材料にない成績"):
            read_script(found, script_for(found, race1=[line]))
    # 材料の「15着以下」は、「5着以下」の根拠にならない
    other = cards("2099-12-06", "大穴狙い", ["3連単"], [facts(reasons={3: "15着以下が1回、5着が1回"})], None, 600)
    with pytest.raises(AIError, match="材料にない成績"):
        read_script(other, script_for(other, race1=["5着以下が1回なのだ"]))
    # 材料にある言い方なら話せる
    said = cards("2099-12-06", "大穴狙い", ["3連単"], [facts(reasons={3: "3着以下は1回だけ"})], None, 600)
    read_script(said, script_for(said, race1=["3着以下は1回だけなのだ"]))


def test_banned_words_are_told_before_writing():
    for word in NEVER:
        assert word in SYSTEM


def test_horse_number_written_in_full_width_is_checked():
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    out = ScriptOut.model_validate(script_for(found, race1=["１３番もいいのだ"]))
    assert any("13番" in x for x in problems(found, out))


def test_banned_words_cover_promises_and_paid_services():
    for word in ("必ず当た", "儲か", "有料", "情報商材", "人気", "オッズ", "倍", "配当"):
        assert word in BANNED
    # 人気・オッズは、材料（馬名・レース名）に含まれていても言わせない
    for word in ("人気", "オッズ", "単勝", "倍"):
        assert word in NEVER and word not in UNLESS_IN_DATA


def test_popularity_word_in_horse_name_does_not_open_a_gap():
    named = facts(marks={"◎": [(3, "ニンキモノ人気")]}, name="架空オッズ記念")
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [named], None, 600)
    with pytest.raises(AIError, match="人気"):
        read_script(found, script_for(found, race1=["3番は3番人気なのだ"]))
    with pytest.raises(AIError, match="オッズ"):
        read_script(found, {**script_for(found), "title": "架空オッズ記念の予想"})


def test_script_is_not_payable():
    # 急がない仕事。枠切れでも追加請求にしない
    assert "script" in ai_queue.AI_KINDS and "script" not in ai_queue.PAYABLE_KINDS


# ---- 説明欄と画面


def test_description_has_credit_notice_and_chapters():
    text = render.description("2099-12-06", "大穴狙い", [(0, "はじめ"), (15, "中山1R"), (40, "まとめ")], "作者名")
    assert CREDIT in text and all(x in text for x in NOTICE) and "立ち絵：作者名" in text
    assert "0:00 はじめ\n0:15 中山1R\n0:40 まとめ" in text


def test_chapters_follow_youtube_rules():
    # 3つ未満、または10秒未満の場面があるときは、目次を付けない
    assert "目次" not in render.description("2099-12-06", "大穴狙い", [(0, "はじめ"), (20, "まとめ")])
    assert "目次" not in render.description("2099-12-06", "大穴狙い", [(0, "a"), (5, "b"), (30, "c")])


def test_slide_is_full_hd_with_and_without_character():
    card = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)[1]
    assert render.slide(card, "字幕なのだ", None).size == (1920, 1080)
    from PIL import Image

    character = Image.new("RGBA", (800, 1200), (0, 255, 0, 255))
    assert render.slide(card, "字幕なのだ" * 20, character).size == (1920, 1080)


def test_wrap_keeps_all_text():
    assert render.wrap("あいうえおかきくけこ", 4) == ["あいうえ", "おかきく", "けこ"]


def test_voicevox_not_running_is_explained():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(base_url="http://voicevox:50021", transport=httpx.MockTransport(refuse))
    with pytest.raises(render.RenderError, match="profile video"):
        render.synthesize("こんにちは", client=client)


def test_voicevox_query_then_synthesis():
    calls = []

    def reply(request):
        calls.append((request.url.path, request.url.params.get("speaker")))
        if request.url.path == "/audio_query":
            return httpx.Response(200, json={"accent_phrases": []})
        return httpx.Response(200, content=b"RIFF")

    client = httpx.Client(base_url="http://voicevox:50021", transport=httpx.MockTransport(reply))
    assert render.synthesize("こんにちは", client=client) == b"RIFF"
    assert calls == [("/audio_query", "3"), ("/synthesis", "3")]


def silence(sec: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        f.writeframes(b"\0\0" * int(24000 * sec))
    return buf.getvalue()


def test_segment_command_pads_and_targets_youtube():
    cmd = render.segment_command("a.txt", "a.wav", "a.mp4", 2.0)
    assert "libx264" in cmd and "yuv420p" in cmd and "aac" in cmd
    assert cmd[cmd.index("-t") + 1] == f"{2.0 + render.GAP:.2f}"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg がない環境")
def test_build_makes_mp4_with_real_ffmpeg(tmp_path):
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    scenes = {c.id: ["話すのだ"] for c in found}
    built = render.build(found, scenes, tmp_path / "work", tmp_path / "out.mp4", tmp_path, voice=lambda *_: silence())
    assert built.file.stat().st_size > 0 and len(built.chapters) == 3


def test_wrap_does_not_split_numbers():
    # 「3,5」や「1,200円」を行の途中で切らない
    assert render.wrap("相手 1,2,3,5", 8) == ["相手 1,2,", "3,5"]
    assert render.wrap("払戻は12,340円", 8) == ["払戻は", "12,340円"]
    assert render.wrap("結果（あ）", 3) == ["結果", "（あ）"]  # 行の終わりに「（」を残さない
    assert render.wrap("あいう 123", 5, 0.5) == ["あいう 123"]  # 半角は幅が狭い
    assert render.wrap("割合：21.7%", 6) == ["割合：", "21.7%"]
    assert render.wrap("あいうえ、お", 4) == ["あいう", "え、お"]  # 行の頭に「、」を置かない


def test_table_shrinks_until_every_ticket_fits():
    tickets = [f"3連単 フォーメーション 1着 8 ／ 2着 4,6,10,11 ／ 3着 2,4,6,10,11（{n}点）" for n in (16, 12, 2)]
    card = cards("2099-12-06", "大穴狙い", ["3連単"], [facts(tickets=tickets)], None, 600)[1]
    size, rows = render.table(card.lines)
    assert size < render.TABLE_SIZE and "".join(rows) == "".join(card.lines)
    assert render.table(["短い"])[0] == render.TABLE_SIZE
    # それでも入らないときは、切れていることを書く
    size, rows = render.table(["あ" * 30] * 40)
    assert size == render.TABLE_MIN and rows[-1] == "…（続きは省略）"
    assert len(rows) * render._line_height(size) <= render.TABLE_HEIGHT


def test_moods_come_from_results_not_ai():
    race = facts()
    hit = RaceResult(order=[(3, "カクウボシ")], trifecta_payout=None, hit=True, payout=1000, stake=600, refund=0)
    found = cards(
        "2099-12-06",
        "大穴狙い",
        ["3連単"],
        [race],
        None,
        600,
        results={race.key: hit},
        settled={"total": {"stake": 600, "payout": 1000, "refund": 0, "profit": 400, "roi": 166}, "waiting": 0},
    )
    moods = {c.id: c.mood for c in found}
    assert moods["race1result"] == "happy" and moods["summary"] == "happy" and moods["race1"] == "normal"


def tone(sec: float, loud_from: float, loud_to: float, rate: int = 24000) -> bytes:
    """前後が無音で、途中だけ音がある WAV。"""
    import array

    samples = array.array("h", (8000 if loud_from <= i / rate < loud_to else 0 for i in range(int(rate * sec))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(samples.tobytes())
    return buf.getvalue()


def test_mouth_opens_only_while_speaking():
    levels = character.loudness(tone(1.0, 0.4, 0.6))
    shapes = character.mouths(levels)
    fps = character.LIP_FPS
    assert shapes[0] == "closed" and shapes[-1] == "closed"
    assert shapes[int(0.5 * fps)] == "open"
    assert character.mouths(character.loudness(silence())) == ["closed"] * len(character.loudness(silence()))


def test_blink_is_periodic_and_short():
    fps = character.LIP_FPS
    eyes = [character.eyes_at(i) for i in range(int(character.BLINK_EVERY * 2 * fps))]
    assert eyes.count("closed") == 2 * character.BLINK_FRAMES and eyes[fps] == "open"


def test_timeline_covers_whole_length_and_merges_same_shapes():
    parts = character.timeline(tone(1.0, 0.4, 0.6), 1.35)
    assert sum(sec for _, _, sec in parts) == pytest.approx(1.35, abs=1 / character.LIP_FPS)
    assert all(a[:2] != b[:2] for a, b in itertools.pairwise(parts))
    assert parts[-1][1] == "closed"  # 話し終えた後の間は、口を閉じる


def make_assets(folder, moods=("normal", "happy")) -> None:
    from PIL import Image

    for mood in moods:
        for eyes in character.EYES:
            for mouth in character.MOUTHS:
                Image.new("RGBA", (40, 80), (0, 200, 0, 255)).save(folder / f"{mood}_{eyes}_{mouth}.png")
    info = {"name": "架空", "credit": "架空の作者", "voice": {"speaker": 7, "speedScale": 1.2}, "moods": list(moods)}
    (folder / "character.json").write_text(__import__("json").dumps(info, ensure_ascii=False), encoding="utf-8")


def test_character_loads_diffs_and_falls_back(tmp_path):
    assert character.load(tmp_path) is None
    make_assets(tmp_path)
    chara = character.load(tmp_path)
    assert chara.animated and chara.voice["speaker"] == 7 and chara.credit == "架空の作者"
    # sad がない素材では normal を使う
    assert chara.pose("sad", "closed", "open") is chara.images[("normal", "closed", "open")]
    # credit.txt があれば、そちらを優先する
    (tmp_path / "credit.txt").write_text("別の表記\n", encoding="utf-8")
    assert render.character_credit(tmp_path) == "別の表記"


def test_empty_credit_file_and_odd_mood_names_are_harmless(tmp_path):
    make_assets(tmp_path, moods=("normal",))
    (tmp_path / "credit.txt").write_text("  \n", encoding="utf-8")
    info = __import__("json").loads((tmp_path / "character.json").read_text(encoding="utf-8"))
    info["moods"] = ["normal", "../外"]  # フォルダの外は読まない
    (tmp_path / "character.json").write_text(__import__("json").dumps(info), encoding="utf-8")
    chara = character.load(tmp_path)
    assert chara.credit == "架空の作者" and {k[0] for k in chara.images} == {"normal"}


def test_bad_voice_setting_is_explained():
    client = httpx.Client(
        base_url="http://voicevox:50021", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    )
    with pytest.raises(render.RenderError, match="声の設定"):
        render.synthesize("こんにちは", "abc", client)
    with pytest.raises(render.RenderError, match="声の設定"):
        render.synthesize("こんにちは", 3, client, style={"speedScale": "速く"})


def test_still_image_still_works(tmp_path):
    from PIL import Image

    Image.new("RGBA", (40, 80)).save(tmp_path / "zundamon.png")
    chara = character.load(tmp_path)
    assert chara is not None and not chara.animated


def test_voice_style_is_applied_and_limited():
    sent = {}

    def reply(request):
        if request.url.path == "/audio_query":
            return httpx.Response(200, json={"accent_phrases": [], "speedScale": 1.0})
        sent.update(__import__("json").loads(request.content))
        return httpx.Response(200, content=b"RIFF")

    client = httpx.Client(base_url="http://voicevox:50021", transport=httpx.MockTransport(reply))
    render.synthesize("こんにちは", 3, client, style={"speedScale": 1.2, "outputSamplingRate": 8000})
    # 決めた話し方だけを変える。それ以外の項目は、立ち絵の設定から変えられない
    assert sent["speedScale"] == 1.2 and "outputSamplingRate" not in sent


def test_frames_listing_repeats_last_image():
    text = render.frames_listing([("a.png", 0.2), ("b.png", 0.4)])
    assert text.splitlines() == [
        "ffconcat version 1.0",
        "file 'a.png'",
        "duration 0.2000",
        "file 'b.png'",
        "duration 0.4000",
        "file 'b.png'",
    ]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg がない環境")
def test_build_animates_character_with_real_ffmpeg(tmp_path):
    make_assets(tmp_path)
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    scenes = {c.id: ["話すのだ"] for c in found}
    built = render.build(
        found, scenes, tmp_path / "work", tmp_path / "out.mp4", tmp_path, voice=lambda *_: tone(1.0, 0.2, 0.8)
    )
    assert built.file.stat().st_size > 0
    assert any(p.name.endswith("_open.png") for p in (tmp_path / "work").iterdir())


# ---- 流れ（確定 → 台本 → 動画）


def locked_plan(c, ids: list | None = None) -> int:
    for n in (1, 2):
        race_id = add(c, n)
        if ids is not None:
            ids.append(race_id)
    pid = start(c)
    day_plans.advance()
    to_done(c, pid)
    assert c.post(f"/api/plans/{pid}/lock").status_code == 200
    return pid


def claim_script(c) -> dict:
    job = c.post("/api/ai/claim", json={}).json()
    assert job and "<data>" in job["prompt"]
    return job


def test_video_needs_locked_plan(env):
    c, _ = env
    add(c, 1)
    pid = start(c)
    r = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"})
    assert r.status_code == 409 and "確定" in r.json()["detail"]


def test_video_flow(env, tmp_path, monkeypatch):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "credit.txt").write_text("架空の作者\n")
    pid = locked_plan(c)
    # 説明文は人気・オッズを見て書いた文なので、台本の材料に入れない
    with models.Session.begin() as s:
        for p in s.query(models.Prediction):
            p.explanation = "説明文：3番人気、単勝12倍の穴馬"

    r = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"})
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    # 作っている間は重ねて頼めない
    assert c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).status_code == 409
    assert c.get(f"/api/plans/{pid}/videos").json()[0]["state"] == "台本を作っています"

    job = claim_script(c)
    # 台本の材料に、人気・オッズを入れない。場面は確定した買い目のとおり
    assert "人気" not in job["prompt"] and "オッズ" not in job["prompt"] and "説明文：" not in job["prompt"]
    assert "id=opening" in job["prompt"] and "id=race1" in job["prompt"] and "id=closing" in job["prompt"]
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {"served_by": "t"}})
    with models.Session() as s:
        video = s.get(models.VideoRow, vid)
        assert video.script["title"] == "2099年12月6日の予想なのだ" and video.model == "t"
        assert [j.kind for j in day_plans.pending(s, ["video"])] == ["video"]

    # 読み上げと ffmpeg は差し替える
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))  # 話者と話し方も渡る
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)
    with models.Session.begin() as s:
        for j in day_plans.pending(s, ["video"]):
            j.status = "完了"

    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["state"] == "完成" and item["file"]
    assert CREDIT in item["description"] and "立ち絵：架空の作者" in item["description"]
    assert "0:00 2099年12月6日 1日の予想まとめ" in item["description"]
    assert c.get(f"/api/videos/{vid}/file").status_code == 200
    # 台本はそのままで、動画だけ作り直せる。失敗しても、前の動画は残っていると分かる
    assert c.post(f"/api/videos/{vid}/render").status_code == 200
    assert c.post(f"/api/videos/{vid}/render").status_code == 409  # 作っている間は重ねない
    with models.Session.begin() as s:
        for j in day_plans.pending(s, ["video"]):
            j.status, j.error = "失敗", "VOICEVOX が動いていません"
    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["state"] == "完成" and "作り直しに失敗" in item["detail"]


def test_bad_script_fails_job_and_keeps_nothing(env):
    c, _ = env
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    c.post(f"/api/ai/{job['id']}/done", json={"data": {"title": "x", "scenes": []}, "usage": {}})
    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["state"] == "失敗" and "場面の並び" in item["detail"]
    with models.Session() as s:
        assert s.get(models.VideoRow, vid).script is None
        assert not day_plans.pending(s, ["video"])
    # 台本がないまま、動画だけは作れない
    assert c.post(f"/api/videos/{vid}/render").status_code == 409


def test_detail_of_one_video(env):
    """詳細の画面。一覧と同じ中身に、どの予想の動画かを足す。失敗した動画も、理由と指示を見られる。"""
    c, _ = env
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "instruction": "短めに"}).json()["id"]
    item = c.get(f"/api/videos/{vid}").json()
    assert item["plan_id"] == pid and item["date"] == "2099-12-06" and item["busy"] is True
    job = claim_script(c)
    c.post(f"/api/ai/{job['id']}/done", json={"data": {"title": "x", "scenes": []}, "usage": {}})
    item = c.get(f"/api/videos/{vid}").json()
    assert item["state"] == "失敗" and "場面の並び" in item["detail"]
    assert item["instruction"] == "短めに" and item["busy"] is False and item["file"] is False
    assert item.items() >= c.get(f"/api/plans/{pid}/videos").json()[0].items()
    assert c.get("/api/videos/999").status_code == 404


def test_missing_file_is_404(env):
    c, _ = env
    assert c.get("/api/videos/999/file").status_code == 404


# ---- 予想と結果の動画（過去の予想を、結果と合わせて振り返る）

RESULT = RaceResult(
    order=[(3, "カクウボシ"), (5, "ユメノミチ"), (1, "アオ")],
    trifecta_payout=23200,
    hit=True,
    stake=600,
    refund=0,
    payout=23200,
)
SETTLED = {"total": {"stake": 1200, "refund": 0, "payout": 23200, "profit": 22000, "roi": 1933.3}, "waiting": 1}


def test_result_scenes_follow_each_race_and_summary_comes_last():
    races = [facts(), facts(key="20991206_中山2R", number=2)]
    found = cards("2099-12-06", "大穴狙い", ["3連単"], races, None, 1200, {"20991206_中山1R": RESULT}, SETTLED)
    assert [c.id for c in found] == ["opening", "race1", "race1result", "race2", "summary", "closing"]
    assert found[0].heading == "2099年12月6日 予想と結果"
    assert found[2].lines[:3] == ["1着 3 カクウボシ", "2着 5 ユメノミチ", "3着 1 アオ"]
    assert "3連単の払戻：23,200円（100円あたり）" in found[2].lines and "的中 払戻 23,200円" in found[2].lines
    assert found[4].lines == [
        "投資：1,200円",
        "払戻：23,200円",
        "収支：+22,000円",
        "回収率：1933.3%",
        "結果待ち：1件（この集計に入っていません）",
    ]


def test_missed_race_says_so():
    miss = RaceResult(order=[(7, "クロ")], trifecta_payout=None, hit=False, stake=600, refund=100, payout=0)
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600, {"20991206_中山1R": miss}, SETTLED)
    assert found[2].lines == ["1着 7 クロ", "不的中", "この買い目：投資 600円、返還 100円"]


def test_payout_words_only_where_the_data_has_them():
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600, {"20991206_中山1R": RESULT}, SETTLED)
    ok = script_for(found, race1result=["3番が勝って、払戻は23200円なのだ"], summary=["収支は+22,000円なのだ"])
    read_script(found, ok)  # 結果の場面では、払戻を話せる。カンマのない金額も同じ数字
    # 「配当」は「払戻」と同じ意味。材料に払戻があれば話せる
    read_script(found, script_for(found, race1result=["配当は23200円なのだ"]))
    for word in ("払戻", "配当"):
        with pytest.raises(AIError, match=word):
            read_script(found, script_for(found, race1=[f"3番の{word}に期待なのだ"]))
    with pytest.raises(AIError, match="材料にない数字"):
        read_script(found, script_for(found, race1result=["払戻は50000円なのだ"]))


def test_result_video_needs_results(env):
    c, _ = env
    pid = locked_plan(c)
    r = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "results": True})
    assert r.status_code == 409 and "結果" in r.json()["detail"]


def add_result(race_id: int, order=(1, 2, 3)) -> None:
    with models.Session.begin() as s:
        s.add(
            models.ResultRow(
                race_id=race_id,
                outcome={"order": list(order), "trifecta_payout": 5000, "cancelled": []},
                payouts={"3連単": {"-".join(map(str, order)): 5000}},
            )
        )


def test_result_video_flow(env, tmp_path, monkeypatch):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    ids: list[int] = []
    pid = locked_plan(c, ids)
    add_result(ids[0])
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "results": True}).json()["id"]
    job = claim_script(c)
    assert "id=race1result" in job["prompt"] and "id=summary" in job["prompt"] and "id=race2result" not in job["prompt"]
    assert "人気" not in job["prompt"] and "オッズ" not in job["prompt"]
    with models.Session() as s:
        found = videos.cards_of(s, s.get(models.VideoRow, vid))  # その年の収支も入る
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {"served_by": "t"}})
    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["results"] is True and item["state"] == "動画を作っています"

    # 台本を書いた後で、別のレースの結果が届いたら、合わないまま作らない
    add_result(ids[1], (4, 5, 6))
    with pytest.raises(videos.NotReady, match="場面が変わりました"):
        videos.make(vid, lambda _: None)


def test_prediction_only_video_ignores_later_results(env, tmp_path, monkeypatch):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    ids: list[int] = []
    pid = locked_plan(c, ids)
    add_result(ids[0])
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    assert "id=race1result" not in job["prompt"] and "予想と結果" not in job["prompt"]
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))  # 話者と話し方も渡る
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    add_result(ids[1], (4, 5, 6))
    videos.make(vid, lambda _: None)
    with models.Session() as s:
        assert s.get(models.VideoRow, vid).description.startswith("2099年12月6日の予想（")


def test_scene_order_in_saved_script_does_not_matter(env, tmp_path, monkeypatch):
    """PostgreSQL の JSONB は、保存すると辞書のキーの並びを変える。並びが変わっても、場面が同じなら作る。"""
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    job = claim_script(c)
    with models.Session() as s:
        found = videos.plan_cards(s, s.get(models.DayPlan, pid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {}})
    with models.Session.begin() as s:
        script = s.get(models.VideoRow, vid).script
        # JSONB と同じく、短いキーから並べ直す（並びだけ違う辞書は「変わっていない」とみなされるので、直接書く）
        scenes = dict(sorted(script["scenes"].items(), key=lambda kv: (len(kv[0]), kv[0])))
        s.execute(update(models.VideoRow).where(models.VideoRow.id == vid).values(script={**script, "scenes": scenes}))
    with models.Session() as s:
        assert list(s.get(models.VideoRow, vid).script["scenes"]) != [card.id for card in found]
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))  # 話者と話し方も渡る
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)
    with models.Session() as s:
        video = s.get(models.VideoRow, vid)
        assert video.script["order"] == [card.id for card in found]
        # 目次は、場面の並び（はじめ → … → まとめ）のまま
        assert video.file and video.description.index("0:00 2099年12月6日") < video.description.index("まとめ")

    # 画面に出す台本も、話す順
    assert list(c.get(f"/api/plans/{pid}/videos").json()[0]["script"]["scenes"]) == [card.id for card in found]


# ---- VOICEVOX を画面から起動・停止する（動かすのは Mac 上の橋渡し）


def test_voicevox_start_goes_through_bridge(env, monkeypatch):
    from app.services import voicevox

    c, _ = env
    monkeypatch.setattr(voicevox, "state", voicevox.VoicevoxState())
    monkeypatch.setattr(voicevox, "version", lambda timeout=2.0: None)
    # 橋渡しが動いていなければ、頼めない
    assert "橋渡し" in c.post("/api/voicevox", json={"action": "start"}).json()["detail"]
    c.post("/api/ai/beat", json={})
    assert c.post("/api/voicevox", json={"action": "start"}).json()["busy"] == "起動"
    assert c.post("/api/voicevox", json={"action": "down"}).status_code == 422
    # 次の合図で1回だけ渡す
    assert c.post("/api/ai/beat", json={}).json()["voicevox"] == "start"
    assert c.post("/api/ai/beat", json={}).json()["voicevox"] is None
    assert c.get("/api/voicevox").json()["busy"] == "起動"
    c.post("/api/ai/voicevox", json={"action": "start", "ok": True, "message": ""})
    monkeypatch.setattr(voicevox, "version", lambda timeout=2.0: "0.26.2")
    shown = c.get("/api/voicevox").json()
    assert shown["running"] and shown["version"] == "0.26.2" and shown["busy"] == "" and shown["last"]["ok"]


def test_voicevox_one_request_at_a_time_and_old_ones_expire(monkeypatch):
    from app.services import voicevox

    monkeypatch.setattr(voicevox, "state", voicevox.VoicevoxState())
    voicevox.ask("start", now=0)
    with pytest.raises(voicevox.Busy):
        voicevox.ask("stop", now=1)
    # 橋渡しが受け取らないまま1分を過ぎた頼みごとは、後から動かさない
    assert voicevox.take(now=voicevox.PENDING_SECONDS + 1) is None
    voicevox.ask("start", now=100)
    assert voicevox.take(now=101) == "start"
    with pytest.raises(voicevox.Busy):
        voicevox.ask("stop", now=102)
    # 結果が届かないまま15分を過ぎたら、終わったものとみなす
    voicevox.ask("stop", now=101 + voicevox.WORKING_SECONDS + 1)
    assert voicevox.state.pending[0] == "stop"


# ---- 2人の掛け合い・BGM・台本のモデル（ADR 0013）


def test_script_needs_both_speakers_and_known_names():
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    solo = {"title": "2099年12月6日の予想", "scenes": [{"id": c.id, "lines": [z("話すのだ")]} for c in found]}
    with pytest.raises(AIError, match="四国めたんのセリフがありません"):
        read_script(found, solo)
    stranger = script_for(found)
    stranger["scenes"][0]["lines"].append({"speaker": "だれか", "text": "こんにちは"})
    with pytest.raises(AIError, match="形"):
        read_script(found, stranger)
    # ツッコミのセリフも、同じ検査を受ける
    with pytest.raises(AIError, match="必ず当た"):
        read_script(found, script_for(found, race1=[z("3番なのだ"), m("必ず当たるなんて言わないの")]))


def test_old_single_speaker_script_still_reads():
    from app.video.script import as_lines

    assert as_lines(["話すのだ", {"speaker": "四国めたん", "text": "そうね"}]) == [
        ("ずんだもん", "話すのだ"),
        ("四国めたん", "そうね"),
    ]


def test_bgm_follows_results_not_ai():
    race = facts()
    miss = RaceResult(order=[(7, "クロ")], trifecta_payout=None, hit=False, payout=0, stake=600, refund=0)
    lost = {"total": {"stake": 600, "payout": 0, "refund": 0, "profit": -600, "roi": 0}, "waiting": 0}
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: miss}, lost)
    assert {c.id: c.bgm for c in found} == {
        "opening": "normal",
        "race1": "normal",
        "race1result": "lose",
        "summary": "lose",
        "closing": "normal",
    }
    hit = RaceResult(order=[(3, "カクウボシ")], trifecta_payout=None, hit=True, payout=900, stake=600, refund=0)
    won = {"total": {"stake": 600, "payout": 900, "refund": 0, "profit": 300, "roi": 150}, "waiting": 0}
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: hit}, won)
    assert [c.bgm for c in found if c.id in ("race1result", "summary")] == ["win", "win"]


def test_bgm_runs_files_and_commands(tmp_path):
    from app.video import bgm

    assert bgm.runs([("normal", 3), ("normal", 2), ("win", 4), ("normal", 1)]) == [
        bgm.Run("normal", 0, 5),
        bgm.Run("win", 5, 4),
        bgm.Run("normal", 9, 1),
    ]
    assert bgm.find(tmp_path) == {}
    (tmp_path / "BGM").mkdir()
    (tmp_path / "BGM" / "win.mp3").write_bytes(b"x")
    (tmp_path / "BGM" / "lose.txt").write_bytes(b"x")  # 曲でないものは読まない
    (tmp_path / "BGM" / "credit.txt").write_text("架空の作曲者\n\n架空の曲\n", encoding="utf-8")
    assert bgm.find(tmp_path) == {"win": tmp_path / "BGM" / "win.mp3"}
    assert bgm.credits(tmp_path) == ["架空の作曲者", "架空の曲"]
    (tmp_path / "BGM" / "credit.txt").write_text("あ" * 300 + "\n" * 2 + "い\n" * 20, encoding="utf-8")
    assert len(bgm.credits(tmp_path)) == bgm.MAX_CREDITS and len(bgm.credits(tmp_path)[0]) == bgm.MAX_CREDIT_CHARS
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"x")
    (tmp_path / "BGM" / "lose.mp3").symlink_to(outside)  # リンクは読まない
    assert "lose" not in bgm.find(tmp_path)
    silent = bgm.piece_command(None, 3.0, tmp_path / "a.wav")
    assert "anullsrc=r=48000:cl=stereo" in silent and silent[silent.index("-t") + 1] == "3.00"
    looped = bgm.piece_command(tmp_path / "BGM" / "win.mp3", 3.0, tmp_path / "b.wav")
    assert looped[looped.index("-stream_loop") + 1] == "-1" and "afade=t=out:st=2.00" in " ".join(looped)
    assert looped[looped.index("-protocol_whitelist") + 1] == "file"
    mix = bgm.mix_command(tmp_path / "v.mp4", tmp_path / "m.wav", tmp_path / "o.mp4", 15)
    assert mix[mix.index("-c:v") + 1] == "copy" and "volume=0.15[b]" in " ".join(mix)


def test_two_characters_stand_on_both_sides():
    from PIL import Image

    card = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)[1]
    zunda = Image.new("RGBA", (400, 800), (0, 255, 0, 255))
    metan = Image.new("RGBA", (400, 800), (255, 0, 0, 255))
    for speaker, pose, other in (("ずんだもん", zunda, metan), ("四国めたん", metan, zunda)):
        img = render.slide(card, "字幕", pose, speaker, other).convert("RGB")
        assert img.size == (1920, 1080)
        # めたんは左、ずんだもんは右（話し手が変わっても立ち位置は同じ）
        assert img.getpixel((100, 400)) == (255, 0, 0) and img.getpixel((1800, 400)) == (0, 255, 0)


@pytest.mark.parametrize("width", [400, 1600])
def test_table_is_between_the_characters(width):
    """表の文字が、2人の絵に隠れない。幅の広い絵でも、表の場所には入らない。"""
    from PIL import Image, ImageChops

    # 幅いっぱいの行を入れて、文字の端を調べる
    card = Card("race1", "見出し", ["あ" * 200])
    base = render.background(card).convert("RGB").crop((0, 140, 1920, 800))
    blank = Image.new("RGB", base.size, base.getpixel((0, 0)))
    left, _, right, _ = ImageChops.difference(base, blank).getbbox()
    pose = Image.new("RGBA", (width, 800), (0, 255, 0, 255))
    img = render.slide(card, "字幕", pose, "ずんだもん", pose).convert("RGB")
    assert (
        img.crop((left, 140, right, 800)).tobytes() == render.background(card).crop((left, 140, right, 800)).tobytes()
    )
    assert img.getpixel((40, 1070)) == img.getpixel((1880, 1070)) == (0, 255, 0)  # 2人とも足元まで立っている


@pytest.mark.parametrize(
    "text", ["あ" * MAX_CHARS, "あい、" * 26 + "12", "あ" * 39 + "\n" + "い" * 20 + "\n" + "う" * 19]
)
def test_long_subtitle_does_not_cover_a_full_table(text):
    """表がいっぱいで、セリフがいちばん長くても、字幕と名前の札は表に重ならない。字幕は途中で切らない。"""
    card = Card("race1", "見出し", ["あ" * 200] * 3 + ["い" * 60] * 4)
    size, rows = render.table(card.lines)
    assert len(rows) * render._line_height(size) > render.TABLE_HEIGHT - render._line_height(size) * 2
    area = (render.TABLE_LEFT, 140, render.TABLE_LEFT + render.TABLE_WIDTH, 170 + render.TABLE_HEIGHT)
    assert render.slide(card, text, None).crop(area).tobytes() == render.background(card).crop(area).tobytes()
    size, rows = render.subtitle_rows(text)
    assert "".join(rows) == text.replace("\n", " ") and len(rows) <= 2
    assert render.subtitle_rows("短いセリフ") == (render.SUBTITLE_SIZE, ["短いセリフ"])


def test_listener_blinks_at_other_times():
    parts = character.duet_timeline(tone(1.0, 0.4, 0.6), 4.0)
    assert sum(p[3] for p in parts) == pytest.approx(4.0, abs=1 / character.LIP_FPS)
    speaker_closed = {i for i, p in enumerate(parts) if p[0] == "closed"}
    listener_closed = {i for i, p in enumerate(parts) if p[2] == "closed"}
    assert speaker_closed and listener_closed and not speaker_closed & listener_closed


def test_each_speaker_has_own_voice_and_credit(tmp_path, monkeypatch):
    for name in ("ずんだもん", "四国めたん"):
        (tmp_path / name).mkdir()
    (tmp_path / "ずんだもん" / "credit.txt").write_text("作者A\n", encoding="utf-8")
    (tmp_path / "四国めたん" / "credit.txt").write_text("作者B\n", encoding="utf-8")
    assert render.character_credit(tmp_path) == "ずんだもん：作者A、四国めたん：作者B"
    asked = []
    monkeypatch.setattr(render, "synthesize", lambda text, speaker, style: asked.append(speaker) or silence())
    speak = render._voice_for(render.load_cast(tmp_path))
    speak("こんにちは", "ずんだもん")
    speak("こんにちは", "四国めたん")
    assert asked == [3, 2]


def test_description_lists_both_voices_and_music():
    text = render.description("2099-12-06", "大穴狙い", [], "", music=["架空の作曲者"])
    assert "VOICEVOX:ずんだもん" in text and "VOICEVOX:四国めたん" in text and "BGM：架空の作曲者" in text


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg がない環境")
def test_build_mixes_bgm_with_real_ffmpeg(tmp_path):
    import subprocess

    (tmp_path / "BGM").mkdir()
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
         str(tmp_path / "BGM" / "normal.wav")],
        check=True,
    )  # fmt: skip
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    scenes = {c.id: [z("話すのだ"), m("そうね")] for c in found}
    built = render.build(found, scenes, tmp_path / "work", tmp_path / "out.mp4", tmp_path, voice=lambda *_: silence())
    assert built.file.stat().st_size > 0 and (tmp_path / "work" / "bgm.wav").exists()


def test_script_model_can_be_chosen(env):
    c, _ = env
    pid = locked_plan(c)
    bad = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "model": "gemini-4-hydrogen-high"})
    assert bad.status_code == 422
    r = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "model": "claude-sonnet-5-5"})
    assert r.status_code == 200, r.text
    assert claim_script(c)["model"] == "claude-sonnet-5-5"


def test_boke_cannot_swap_finishing_order():
    race = facts()
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: RESULT}, SETTLED)
    ok = script_for(found, race1result=[z("3番カクウボシが1着なのだ"), m("5番は2着だったわね")])
    read_script(found, ok)
    bad = script_for(found, race1result=[z("5番が1着なのだ"), m("違うわ、3番よ")])
    with pytest.raises(AIError, match="着順が結果と違います"):
        read_script(found, bad)


def test_reasons_with_popularity_words_are_not_material():
    from app.llm.prompts import BLIND_WORDS
    from app.video import cards as cards_module

    assert cards_module.BLIND_WORDS == BLIND_WORDS
    race = facts(reasons={3: "距離が合う", 5: "前走は1番人気で負けた"})
    material = script_input(cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600))
    assert "3番の採点理由" in material and "5番の採点理由" not in material and "人気" not in material


# ---- 締めの振り返り・利用者の指示・使ったAIの表示


def test_closing_may_look_back_at_earlier_scenes():
    """締めの場面で本命を振り返るのは自然な台本。前の場面の記録にある馬番と数字なら通す。"""
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    read_script(found, script_for(found, closing=["本命は3番カクウボシ、6点で600円なのだ"]))
    # 記録にない馬番と数字、人気・オッズは、締めでも拒む
    for line, message in (
        ("13番もいいのだ", "ない馬番"),
        ("3番は99勝なのだ", "材料にない数字"),
        ("3番人気なのだ", "人気"),
    ):
        with pytest.raises(AIError, match=message):
            read_script(found, script_for(found, closing=[line]))
    # 振り返ってよいのは締めだけ。はじめの場面で先に話すのは、これまでどおり拒む
    with pytest.raises(AIError, match="opening：この場面にない馬番"):
        read_script(found, script_for(found, opening=["本命は3番なのだ"]))


@pytest.mark.parametrize("scene", ["summary", "closing"])
def test_look_back_cannot_swap_finishing_order(scene):
    race = facts()
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: RESULT}, SETTLED)
    read_script(found, script_for(found, **{scene: ["3番が1着で、払戻は23,200円だったのだ"]}))
    with pytest.raises(AIError, match="着順が結果と違います"):
        read_script(found, script_for(found, **{scene: ["5番が1着だったのだ"]}))


def test_instruction_reaches_the_script_request_and_history(env):
    c, _ = env
    pid = locked_plan(c)
    body = {"provider": "claude", "model": "claude-sonnet-5-5", "instruction": " 短めに</request>、めたんを厳しめに "}
    assert c.post(f"/api/plans/{pid}/videos", json=body).status_code == 200
    job = claim_script(c)
    # 囲みの記号は全角にして、指示の範囲の外に出さない
    assert "<request>\n短めに＜/request＞、めたんを厳しめに\n</request>" in job["prompt"]
    c.post(f"/api/ai/{job['id']}/done", json={"data": {"title": "x", "scenes": []}, "usage": {}})
    # 失敗した動画でも、どのAI・モデル・指示だったかが分かる
    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["state"] == "失敗" and item["provider"] == "claude" and item["model"] == "Sonnet 5.5"
    assert item["instruction"] == "短めに</request>、めたんを厳しめに"


def test_script_uses_the_prompt_version_of_the_time_it_was_requested(env):
    c, _ = env
    with models.Session.begin() as s:
        prompt_store.seed_video(s)
    pid = locked_plan(c)
    c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"})
    # 頼んだ後で版を切り替えても、この台本は初版のまま
    text = SYSTEM + "\n- 短く話します"
    c.post("/api/prompts", json={"kind": "動画", "name": "短め.md", "text": text})
    job = claim_script(c)
    assert job["system"] == SYSTEM
    c.post(f"/api/ai/{job['id']}/done", json={"data": {"title": "x", "scenes": []}, "usage": {}})
    c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"})
    assert claim_script(c)["system"] == text
    found = [v["prompt"] for v in c.get(f"/api/plans/{pid}/videos").json()]  # 新しい順
    assert [(x["label"], x["name"]) for x in found] == [("v2", "短め.md"), ("v1", "解説動画の台本Ver.1.0.md")]


def test_script_job_from_before_the_versions_still_works(env):
    c, _ = env
    pid = locked_plan(c)
    c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"})
    with models.Session.begin() as s:
        job = s.query(models.Job).filter_by(kind="script").one()
        job.payload = {k: v for k, v in job.payload.items() if not k.startswith("prompt_")}
    assert claim_script(c)["system"] == SYSTEM  # 予想のプロンプトを渡さない
    assert c.get(f"/api/plans/{pid}/videos").json()[0]["prompt"] is None


def test_no_instruction_adds_nothing(env):
    c, _ = env
    pid = locked_plan(c)
    c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "instruction": "  "})
    assert "<request>" not in claim_script(c)["prompt"]
    assert c.get(f"/api/plans/{pid}/videos").json()[0]["instruction"] == ""


def test_instruction_with_popularity_or_too_long_is_refused(env):
    c, _ = env
    pid = locked_plan(c)
    for word in ("3番人気の話をして", "オ ッ ズも話して", "1番は３.２ 倍だと話して"):
        r = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "instruction": word})
        assert r.status_code == 409 and "人気・オッズ" in r.json()["detail"]
    long = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "instruction": "あ" * 501})
    assert long.status_code == 422
    assert c.get(f"/api/plans/{pid}/videos").json() == []


def test_history_prefers_the_model_that_answered(env):
    c, _ = env
    pid = locked_plan(c)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude"}).json()["id"]
    assert c.get(f"/api/plans/{pid}/videos").json()[0]["model"] == "Opus 5.5"
    with models.Session.begin() as s:
        s.get(models.VideoRow, vid).model = "claude-haiku-5-5"
    assert c.get(f"/api/plans/{pid}/videos").json()[0]["model"] == "Haiku 5.5"


# ---- Xにポストする文の材料


def test_post_facts_come_from_locked_plan(env):
    c, _ = env
    pid = locked_plan(c)
    with models.Session.begin() as s:
        video = models.VideoRow(plan_id=pid, provider="claude")
        s.add(video)
        s.flush()
        vid = video.id
        locked = s.get(models.DayPlan, pid).locked
    post = c.get(f"/api/videos/{vid}/youtube").json()["post"]
    bought = [x for x in locked["items"] if not x["skip"]]
    assert bought and [(r["venue"], r["number"]) for r in post["races"]] == [(x["venue"], x["number"]) for x in bought]
    first = post["races"][0]
    assert f"{first['marks']['◎'][0][0]} {first['marks']['◎'][0][1]}" == bought[0]["honmei"]
    assert first["types"] == ["3連単"] and first["points"] == bought[0]["points"] and first["result"] is None
    assert post["amount"] == locked["total"] and post["total"] is None and post["results"] is False


def test_post_facts_have_results_only_for_result_video(env):
    c, _ = env
    ids: list = []
    pid = locked_plan(c, ids)
    add_result(ids[0])
    with models.Session.begin() as s:
        plain, with_results = (models.VideoRow(plan_id=pid, provider="claude", results=r) for r in (False, True))
        s.add_all([plain, with_results])
        s.flush()
        one, two = plain.id, with_results.id
    assert c.get(f"/api/videos/{one}/youtube").json()["post"]["total"] is None
    post = c.get(f"/api/videos/{two}/youtube").json()["post"]
    settled = c.get(f"/api/plans/{pid}").json()["settlement"]
    assert post["total"] == {
        "profit": settled["total"]["profit"],
        "roi": settled["total"]["roi"],
        "waiting": settled["waiting"],
    }
    results = [r["result"] for r in post["races"]]
    assert {"hit": settled["rows"][0]["hit"], "payout": settled["rows"][0]["payout"]} in results


def test_post_facts_missing_does_not_break_upload_page(env):
    c, _ = env
    with models.Session.begin() as s:
        plan = models.DayPlan(date="2099-12-06", config={"style": "大穴狙い"}, stage="完了", locked={})
        s.add(plan)
        s.flush()
        s.add(models.VideoRow(plan_id=plan.id, provider="claude"))
    reply = c.get("/api/videos/1/youtube")
    assert reply.status_code == 200 and reply.json()["post"] is None


# ---- 答え合わせと反省の動画（ADR 0017）

ACCURACY = {"races": 20, "honmei_win": 15.0, "honmei_place": 45.0, "unmarked": 21.7, "winner_ranks": [1, 4, 9, None]}
REFLECTION = {
    "target": "レース選び",
    "scope": "2099-12-06",
    "edits": 1,
    "version": 2,
    "status": "まだ使っていません",
    "summary": "20レース中、10万円以上は3レースだけでした。",
    "changes": ["穴馬は2・3着に入る形が多い。"],
    "held": ["ハンデ戦は2レースだけなので見送る。"],
    "left_out": True,
}


def review_cards(**k) -> list[Card]:
    race = facts(ranks={3: 1, 5: 4, 1: 9})
    review = {"accuracy": ACCURACY, "reflections": [{**REFLECTION, **k}]}
    return cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: RESULT}, SETTLED, review)


def test_review_scenes_come_between_summary_and_closing():
    found = review_cards()
    ids = [c.id for c in found]
    assert ids == ["opening", "race1", "race1result", "summary", "review", "reflect1", "closing"]
    assert found[0].heading == "2099年12月6日 答え合わせと反省"
    assert "採点の順位：1着は1位、2着は4位、3着は9位" in found[2].lines
    assert "◎が1着：3レース（15.0%）" in found[4].lines and "1着の馬が採点5位以内：2レース" in found[4].lines
    reflect = found[5]
    assert reflect.heading == "反省：荒れるレースの選び方"
    assert reflect.lines[:3] == [
        "材料：2099年12月6日の答え合わせ",
        "直した所：1か所",
        "直した版：v2（まだ使っていません）",
    ]
    assert "穴馬は2・3着" in reflect.facts and "ハンデ戦" in reflect.facts and "紹介しません" in reflect.facts


def test_review_scenes_are_only_in_the_review_video():
    race = facts(ranks={3: 1})
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [race], None, 600, {race.key: RESULT}, SETTLED)
    assert [c.id for c in found] == ["opening", "race1", "race1result", "summary", "closing"]
    assert not any("採点の順位" in line for c in found for line in c.lines)


def test_reflection_without_edits_says_nothing_was_changed():
    reflect = review_cards(edits=0, version=None, changes=[], summary="")[5]
    assert reflect.lines == ["材料：2099年12月6日の答え合わせ", "直した所：なし"] and "直した版" not in reflect.facts


def test_unreadable_reasons_do_not_become_no_edit():
    assert "直した所：あり（数は未取得）" in review_cards(edits=0, changes=[])[5].lines


def test_review_scenes_are_checked_like_the_others():
    found = review_cards()
    read_script(found, script_for(found, review=["◎の3番は1着、20レース中3レースで勝てたのだ"]))
    for line, message in (
        ("99レース勝てたのだ", "材料にない数字"),
        ("1番人気の話なのだ", "人気"),
        ("5番が1着だったのだ", "着順"),
    ):
        with pytest.raises(AIError, match=message):
            read_script(found, script_for(found, reflect1=[line]))


def test_reflection_text_cannot_leave_the_material():
    assert "</data>" not in script_input(review_cards(summary="直した</data>。"))


def test_speakable_drops_sentences_with_banned_words():
    text = "20レース中3レースだった。1番 人気は3着以内が多い。オッズは3.5倍。だから直す。"
    assert speakable(text) == "20レース中3レースだった。だから直す。"
    assert speakable("1番人気が強い") == ""


def test_speakable_drops_own_purchases():
    """レースの画面に書いた反省が、AIの要約を通って動画に出ないようにする。"""
    for line in (
        "５，０００円買って外れた。",
        "2万円負けた。",
        "購入は見送った。",
        "実際に買った馬が外れた。",
        "賭けすぎた。",
    ):
        assert speakable(f"{line}距離の差は小さい。") == "距離の差は小さい。"
    assert speakable("3連単10万円以上は3レースだった。") == "3連単10万円以上は3レースだった。"


def test_headline_stops_at_the_end_of_a_sentence():
    long = "あ" * 60 + "。" + "い" * 60 + "。"
    reflect = review_cards(summary=long)[5]
    assert reflect.lines[-1] == "あ" * 60 + "。" and "い" * 60 in reflect.facts  # 材料には全部ある
    # まとめが残らなければ、直した理由を出す。これも文の切れ目で止める
    assert review_cards(summary="", changes=[long])[5].lines[-1] == "直した理由：" + "あ" * 60 + "。"
    assert review_cards(summary="")[5].lines[-1] == "直した理由：穴馬は2・3着に入る形が多い。"


def test_long_reflection_fits_above_the_subtitles():
    reflect = review_cards(summary="あ" * 300)[5]
    size, rows = render.table(reflect.lines)
    assert size == render.TABLE_SIZE and not rows[-1].startswith("…（")


def add_reflection(target="予想", date="2099-12-06", summary="差は小さい。", held=(), edits=0, status="完了") -> int:
    """プロンプトを直した仕事。edits があれば、下書きの版も作る。"""
    with models.Session.begin() as s:
        version = None
        if edits:
            out = revise.Revision(
                summary=summary,
                edits=[
                    revise.Edit(before=f"秘密の前{i}", after="秘密の後", reason=f"{i}件目の理由。")
                    for i in range(1, edits + 1)
                ],
                held=list(held),
            )
            version = 50
            s.add(
                models.PromptRow(
                    kind=target, version=version, name="n", text="秘密", hash="h", note=revise.note_of(out)
                )
            )
        payload = {"target": target, "date": date, "summary": summary, "held": list(held), "draft_version": version}
        if status != "完了":  # 終わっていない仕事には、まとめがない
            payload = {"target": target, "date": date}
        job = models.Job(kind="revise", payload=payload, status=status)
        s.add(job)
        s.flush()
        return job.id


def test_review_video_needs_results_and_a_reflection(env):
    c, _ = env
    ids: list[int] = []
    pid = locked_plan(c, ids)
    body = {"provider": "claude", "reflection": "day"}
    r = c.post(f"/api/plans/{pid}/videos", json=body)
    assert r.status_code == 409 and "結果" in r.json()["detail"]
    add_result(ids[0])
    add_reflection(status="失敗")
    add_reflection(date="2099-12-05")  # 別の日の反省は使わない
    add_reflection(date=None)
    r = c.post(f"/api/plans/{pid}/videos", json=body)
    assert r.status_code == 409 and "反省がまだありません" in r.json()["detail"]
    assert c.get(f"/api/plans/{pid}/videos").json() == []  # AIの枠を使う前に断る
    found = c.get(f"/api/plans/{pid}/reflections").json()
    assert found["day"] == [] and [x["scope"] for x in found["all"]] == ["全期間"]


def test_review_video_flow_keeps_the_reflection_it_was_asked_with(env, tmp_path, monkeypatch):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("ASSET_DIR", str(tmp_path / "assets"))
    ids: list[int] = []
    pid = locked_plan(c, ids)
    add_result(ids[0])
    add_reflection("予想", summary="古いまとめ。")
    add_reflection("予想", summary="距離の差が小さい。", held=["騎手の配点。"])
    add_reflection("レース選び", summary="1番人気が弱い。形を直す。", edits=2)
    vid = c.post(f"/api/plans/{pid}/videos", json={"provider": "claude", "reflection": "day"}).json()["id"]
    # 頼んだ後で反省が増えても、場面は変わらない
    add_reflection("予想", summary="新しいまとめ。")
    job = claim_script(c)
    prompt = job["prompt"]
    assert (
        "id=reflect1" in prompt
        and "id=reflect2" in prompt
        and "距離の差が小さい。" in prompt
        and "騎手の配点。" in prompt
    )
    assert "形を直す。" in prompt and "1件目の理由。" in prompt and "2件目の理由。" in prompt
    for word in ("人気", "オッズ", "秘密", "古いまとめ", "新しいまとめ"):  # プロンプトの中身も入れない
        assert word not in prompt
    with models.Session() as s:
        found = videos.cards_of(s, s.get(models.VideoRow, vid))
    c.post(f"/api/ai/{job['id']}/done", json={"data": script_for(found), "usage": {"served_by": "t"}})
    item = c.get(f"/api/plans/{pid}/videos").json()[0]
    assert item["kind"] == "答え合わせと反省" and item["results"] and item["state"] == "動画を作っています"
    monkeypatch.setattr(render, "synthesize", lambda text, **_: silence(12))
    monkeypatch.setattr(render, "_run", lambda cmd: open(cmd[-1], "wb").close())
    videos.make(vid, lambda _: None)
    with models.Session() as s:
        assert s.get(models.VideoRow, vid).description.startswith("2099年12月6日の答え合わせと反省（")
    info = c.get(f"/api/videos/{vid}/youtube").json()
    assert info["video"]["kind"] == info["post"]["kind"] == "答え合わせと反省"


# ---- 日付の書き方


@pytest.mark.parametrize(
    "text, expected",
    [
        ("【2099-12-06】答え合わせ", "【2099年12月6日】答え合わせ"),
        ("2099/12/06 と 2099/1/2", "2099年12月6日 と 2099年1月2日"),
        ("2099年12月06日の予想", "2099年12月6日の予想"),
        ("2099年12月6日の予想", "2099年12月6日の予想"),
        ("２０９９年１２月０６日の予想", "2099年12月6日の予想"),  # 全角
        ("２０９９－１２－０６と２０９９／１／２", "2099年12月6日と2099年1月2日"),
        ("3連単 1-2-3、2099-13-40、12099-12-06", "3連単 1-2-3、2099-13-40、12099-12-06"),  # 日付でないもの
    ],
)
def test_japanese_date(text, expected):
    assert japanese_date(text) == expected


def test_script_dates_are_written_in_one_way():
    """AIがどの書き方をしても、題名とセリフの日付は「2099年12月6日」になる。"""
    found = cards("2099-12-06", "大穴狙い", ["3連単"], [facts()], None, 600)
    raw = script_for(found)
    raw["title"] = "【2099-12-06】大穴の予想なのだ"
    raw["scenes"][0]["lines"][0]["text"] = "2099/12/06の予想なのだ"
    out = read_script(found, raw)
    assert out.title == "【2099年12月6日】大穴の予想なのだ"
    assert out.scenes[0].lines[0].text == "2099年12月6日の予想なのだ"


def test_old_titles_are_shown_with_the_same_date_format(env):
    """前に作った動画の題名と説明欄も、画面には同じ書き方で出す。保存した値は変えない。"""
    client, _ = env
    plan_id = locked_plan(client)
    with models.Session.begin() as s:
        row = models.VideoRow(plan_id=plan_id, provider="claude", title="【2099-12-06】予想")
        row.description = "2099-12-06の予想（大穴狙い）"
        row.script = {"title": row.title, "order": [], "scenes": {}}
        s.add(row)
    item = client.get(f"/api/plans/{plan_id}/videos").json()[0]
    assert item["title"] == item["script"]["title"] == "【2099年12月6日】予想"
    assert item["description"].startswith("2099年12月6日の予想")
    with models.Session() as s:
        assert s.query(models.VideoRow).one().title == "【2099-12-06】予想"
