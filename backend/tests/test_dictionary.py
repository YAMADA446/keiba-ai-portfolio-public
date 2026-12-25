"""VOICEVOX の辞書（ADR 0027）。本物の VOICEVOX は呼ばない。"""

import json

import httpx
import pytest
from app.video import dictionary, reading, render
from test_video_settings import studio  # noqa: F401


class Engine:
    """辞書だけを持つ、架空の VOICEVOX。"""

    def __init__(self):
        self.words, self.writes = {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=self.words)
        self.writes.append(request.method)
        if request.method == "DELETE":
            del self.words[request.url.path.rsplit("/", 1)[1]]
        else:
            assert request.url.path == "/import_user_dict" and request.url.params["override"] == "true"
            self.words |= json.loads(request.content)
        return httpx.Response(204)

    def accents(self) -> dict:
        return {w["surface"]: w["accent_type"] for w in self.words.values()}


def test_dictionary_becomes_the_same_as_registered():
    engine = Engine()
    engine.words["other"] = dictionary.entry("ベツ", 1)  # このアプリが入れていない言葉
    client = httpx.Client(transport=httpx.MockTransport(engine), base_url="http://voicevox")
    dictionary.sync(client, {"カクウ": 0, "エーアイ": 1})
    assert engine.accents() == {"ベツ": 1, "カクウ": 0, "エーアイ": 1}
    dictionary.sync(client, {"カクウ": 0, "エーアイ": 1})
    assert engine.writes == ["POST"]  # 同じなら書かない
    dictionary.sync(client, {"カクウ": 2})  # 直した言葉は上書きし、消した言葉は外す
    assert engine.accents() == {"ベツ": 1, "カクウ": 2}


def test_moras_are_counted_like_voicevox():
    assert reading.moras("キャット") == ["キャ", "ッ", "ト"]
    assert reading.moras("ファッション") == ["ファ", "ッ", "ショ", "ン"]
    assert reading.moras("カァ") == ["カ", "ァ"]
    for bad in ("カァァ", "カッッ", "カヮ"):
        with pytest.raises(reading.BadReading, match="小さいかな"):
            reading.clean("架空", bad)


def test_accent_must_fit_the_reading(studio):  # noqa: F811
    c, *_ = studio
    post = lambda accent: c.post(  # noqa: E731
        "/api/video-readings", json={"word": "架空", "reading": "かくう", "accent": accent}
    )
    for accent in (-1, 4):
        assert post(accent).status_code == 422
    made = post(3).json()
    assert made["accent"] == 3
    url = f"/api/video-readings/{made['id']}"
    assert c.put(url, json={"word": "架空", "reading": "かく", "accent": 3}).status_code == 422
    assert c.put(url, json={"word": "架空", "reading": "かく", "accent": 1}).json()["accent"] == 1
    # アクセントを書かなければ、VOICEVOX に任せる
    assert c.put(url, json={"word": "架空", "reading": "かく"}).json()["accent"] is None


def test_same_reading_needs_the_same_accent(studio):  # noqa: F811
    c, *_ = studio
    add = lambda word, accent: c.post(  # noqa: E731
        "/api/video-readings", json={"word": word, "reading": "かくう", "accent": accent}
    )
    first = add("架空", 1).json()
    refused = add("仮空", 2)
    assert refused.status_code == 409 and "架空" in refused.json()["detail"]
    assert add("仮空", 1).status_code == 200 and add("火空", None).status_code == 200
    c.delete(f"/api/video-readings/{first['id']}")


def test_draft_is_heard_but_not_saved(studio, monkeypatch):  # noqa: F811
    c, *_ = studio
    c.post("/api/video-readings", json={"word": "架空", "reading": "かくう", "accent": 1})
    said, used = [], []
    monkeypatch.setattr(render, "use_dictionary", used.append)
    monkeypatch.setattr(render, "synthesize", lambda text, **_: said.append(text) or b"RIFF")
    draft = {"word": "甲山", "reading": "こうざん", "accent": 2}
    ask = lambda **extra: c.post("/api/video-readings/speak", json={"text": "架空の甲山", **extra})  # noqa: E731
    assert ask(draft=draft).status_code == 200 and ask().status_code == 200
    assert said == ["カクウのコウザン", "カクウの甲山"]
    assert used == [{"カクウ": 1, "コウザン": 2}, {"カクウ": 1}]
    assert ask(draft={**draft, "accent": 9}).status_code == 422
    assert [x["word"] for x in c.get("/api/video-readings").json()] == ["架空"]


def test_video_lines_use_the_registered_accents(monkeypatch):
    used = []
    monkeypatch.setattr(render, "use_dictionary", used.append)
    monkeypatch.setattr(render, "synthesize", lambda text, **_: text.encode())
    voice = render._voice_for({}, {"架空": "カクウ"}, accents={"カクウ": 1})
    assert voice("架空なのだ", "ずんだもん") == "カクウなのだ".encode()
    assert used == [{"カクウ": 1}]  # セリフごとに合わせる
