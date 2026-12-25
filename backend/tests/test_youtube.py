"""YouTube へのアップ（ADR 0012）。本物の Google・YouTube は呼ばない。"""

import io
import json
import stat
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from app import models
from app.services import thumbnails, youtube
from PIL import Image

CHANNEL = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
SECRET_REFRESH = "refresh-secret-123"


class FakeGoogle:
    """Google と YouTube の代わり。受けた要求を残す。"""

    def __init__(self, channel=CHANNEL):
        self.channel = channel
        self.calls: list[httpx.Request] = []
        self.fail: dict[str, httpx.Response] = {}
        self.raise_on: dict[str, type[httpx.TransportError]] = {}  # その道で、つながりが切れる

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path in self.raise_on:
            raise self.raise_on[path]("切れた", request=request)
        for key, response in self.fail.items():
            if key in path:
                return response
        if path == "/token":
            return httpx.Response(200, json={"access_token": "access-1", "refresh_token": SECRET_REFRESH})
        if path == "/revoke":
            return httpx.Response(200)
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": self.channel, "snippet": {"title": "架空チャンネル"}}]})
        if path.endswith("/playlists") and request.method == "GET":
            items = [{"id": "PL" + "x" * 16, "snippet": {"title": "予想"}, "status": {"privacyStatus": "public"}}]
            return httpx.Response(200, json={"items": items})
        if path.endswith("/playlists"):
            return httpx.Response(200, json={"id": "PL" + "n" * 16})
        if path.endswith("/thumbnails/set"):
            return httpx.Response(200, json={"items": []})
        if path == "/upload/session/1":
            return httpx.Response(200, json={"id": "vid12345678"})
        if path.startswith("/upload/"):
            return httpx.Response(200, headers={"location": "https://www.googleapis.com/upload/session/1"})
        if path.endswith("/playlistItems"):
            return httpx.Response(200, json={"id": "item"})
        return httpx.Response(404, json={"error": {"message": "not found", "errors": []}})

    def paths(self) -> list[str]:
        return [r.url.path for r in self.calls]

    def body(self, part: str) -> dict:
        return next(json.loads(r.content) for r in self.calls if part in r.url.path and r.content)


@pytest.fixture
def yt(env, tmp_path, monkeypatch):
    c, _ = env
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("YOUTUBE_TOKEN_FILE", str(tmp_path / "secret" / "token.json"))
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "client-id")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "client-secret")
    google = FakeGoogle()
    monkeypatch.setattr(youtube, "_client", lambda timeout=60: httpx.Client(transport=httpx.MockTransport(google)))
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "2099-12-06_1.mp4").write_bytes(b"\0" * 1000)
    with models.Session.begin() as s:
        plan = models.DayPlan(date="2099-12-06", config={"style": "大穴狙い"}, stage="完了", locked={})
        s.add(plan)
        s.flush()
        s.add(
            models.VideoRow(
                plan_id=plan.id,
                provider="claude",
                title="架空の予想なのだ",
                description="説明<b>\nVOICEVOX:ずんだもん",
                file="2099-12-06_1.mp4",
                script={"title": "x", "scenes": {}},
            )
        )
    return c, google


def connect(c, google) -> None:
    """画面の「つなぐ」から Google の同意を経て戻ってくるまで。"""
    url = c.get("/api/youtube/login", follow_redirects=False).headers["location"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    back = c.get(
        f"/api/youtube/callback?state={state}&code=abc",
        headers={"Sec-Fetch-Site": "cross-site"},
        follow_redirects=False,
    )
    assert back.headers["location"] == "/youtube?connected=1"


def configure(c, **extra) -> dict:
    body = dict(
        channel_id=CHANNEL,
        title_template="【{kind}】{title}｜{date}",
        tags=["競馬", "ずんだもん", "競馬"],
        privacy="private",
        category="17",
        playlist_prediction="",
        playlist_results="",
    )
    body.update(extra)
    return c.put("/api/youtube/settings", json=body)


def send(c, **extra):
    draft = c.get("/api/videos/1/youtube").json()["draft"]
    body = {**draft, "confirm": True, **extra}
    body.pop("channel_id")
    return c.post("/api/videos/1/youtube", json=body)


def run_job(c) -> None:
    with models.Session() as s:
        job = s.query(models.Job).filter_by(kind="youtube").order_by(models.Job.id.desc()).first()
        upload_id = job.payload["upload_id"]
    youtube.upload(upload_id, lambda _: None)


# ---- つなぐ


def test_login_uses_state_and_pkce(yt):
    c, _ = yt
    url = c.get("/api/youtube/login", follow_redirects=False).headers["location"]
    query = parse_qs(urlsplit(url).query)
    assert url.startswith(youtube.AUTH_URL)
    assert query["code_challenge_method"] == ["S256"] and query["access_type"] == ["offline"]
    assert query["scope"] == [youtube.SCOPE] and query["state"][0]


def test_callback_rejects_unknown_state(yt):
    c, google = yt
    back = c.get(
        "/api/youtube/callback?state=forged&code=abc", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False
    )
    assert back.headers["location"].startswith("/youtube?error=")
    assert google.calls == [] and youtube.load_token() is None


def test_only_the_callback_accepts_cross_site(yt):
    c, _ = yt
    assert c.get("/api/youtube", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/api/youtube/callback", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_token_is_kept_private_and_never_shown(yt, tmp_path):
    c, google = yt
    connect(c, google)
    path = tmp_path / "secret" / "token.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    shown = c.get("/api/youtube").text
    assert SECRET_REFRESH not in shown and "client-secret" not in shown
    assert c.get("/api/youtube").json()["channel"] == {"id": CHANNEL, "title": "架空チャンネル"}
    # 秘密の値は DB に置かない
    with models.Session() as s:
        row = s.get(models.YoutubeSettings, 1)
        assert SECRET_REFRESH not in json.dumps({k: str(v) for k, v in vars(row).items()})


def test_disconnect_forgets_token(yt):
    c, google = yt
    connect(c, google)
    assert c.post("/api/youtube/disconnect").status_code == 200
    assert youtube.load_token() is None and "/revoke" in google.paths()


def test_login_without_client_is_explained(yt, monkeypatch):
    c, _ = yt
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "")
    back = c.get("/api/youtube/login", follow_redirects=False)
    assert back.headers["location"].startswith("/youtube?error=")


# ---- 設定


def test_settings_are_checked(yt):
    c, _ = yt
    assert configure(c, channel_id="UCshort").status_code == 409
    assert "{title}" in configure(c, title_template="{oops}").json()["detail"]
    assert configure(c, title_template="{title").status_code == 409
    assert configure(c, playlist_prediction="PL" + "z" * 16).status_code == 409  # 読み込んでいない再生リスト
    assert configure(c, tags=["a<b"]).status_code == 409
    assert configure(c, tags=["長" * 501]).status_code == 409
    saved = configure(c).json()["settings"]
    assert saved["tags"] == ["競馬", "ずんだもん"] and saved["privacy"] == "private"


def test_default_privacy_is_private(yt):
    c, _ = yt
    assert c.get("/api/youtube").json()["settings"]["privacy"] == "private"


def test_playlists_are_loaded_and_created(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    loaded = c.post("/api/youtube/playlists/load").json()["settings"]["playlists"]
    assert loaded == [{"id": "PL" + "x" * 16, "title": "予想", "privacy": "public"}]
    made = c.post("/api/youtube/playlists", json={"title": "結果", "privacy": "private"}).json()
    assert {p["title"] for p in made["settings"]["playlists"]} == {"予想", "結果"}
    assert configure(c, playlist_results="PL" + "n" * 16).status_code == 200


def test_draft_fills_base_title_and_tags(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    draft = c.get("/api/videos/1/youtube").json()["draft"]
    assert draft["title"] == "【予想】架空の予想なのだ｜2099年12月6日"
    assert draft["tags"] == ["競馬", "ずんだもん"] and draft["privacy"] == "private"
    assert "<" not in draft["description"] and "VOICEVOX:ずんだもん" in draft["description"]


# ---- 上げる


def test_upload_needs_confirmation(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    assert send(c, confirm=False).status_code == 422
    body = c.get("/api/videos/1/youtube").json()["draft"]
    body.pop("channel_id")
    assert c.post("/api/videos/1/youtube", json=body).status_code == 422
    with models.Session() as s:
        assert s.query(models.Job).filter_by(kind="youtube").count() == 0


def test_upload_flow(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    c.post("/api/youtube/playlists/load")
    configure(c, playlist_prediction="PL" + "x" * 16)
    assert send(c).status_code == 200
    run_job(c)
    meta = google.body("/upload/youtube/v3/videos")
    assert meta["status"]["privacyStatus"] == "private" and meta["status"]["selfDeclaredMadeForKids"] is False
    assert meta["snippet"]["title"] == "【予想】架空の予想なのだ｜2099年12月6日"
    assert meta["snippet"]["tags"] == ["競馬", "ずんだもん"] and meta["snippet"]["categoryId"] == "17"
    assert google.body("/playlistItems")["snippet"]["playlistId"] == "PL" + "x" * 16
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "完了" and item["youtube_id"] == "vid12345678" and item["privacy"] == "非公開"
    # 2回目は、確かめる欄がないと受け付けない
    assert send(c).status_code == 409
    assert send(c, again=True).status_code == 200


def test_other_channel_in_settings_blocks_upload(yt):
    c, google = yt
    connect(c, google)
    configure(c, channel_id=OTHER)
    reply = send(c)
    assert reply.status_code == 409 and "違います" in reply.json()["detail"]


def test_channel_is_checked_again_just_before_upload(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    assert send(c).status_code == 200
    google.channel = OTHER  # つないだ後で、アカウントのチャンネルが変わった
    with pytest.raises(youtube.YoutubeError, match="違います"):
        run_job(c)
    assert not any(p.startswith("/upload/") for p in google.paths())
    assert c.get("/api/videos/1/youtube").json()["uploads"][0]["status"] == "失敗"


def test_interrupted_upload_is_not_sent_twice(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    with models.Session.begin() as s:
        s.query(models.YoutubeUpload).update({"status": "上げています"})
    google.calls.clear()
    with pytest.raises(youtube.YoutubeError, match="途中で止まりました"):
        run_job(c)
    assert google.calls == []
    assert c.get("/api/videos/1/youtube").json()["uploads"][0]["status"] == "失敗"


def test_second_upload_while_waiting_is_refused(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    assert send(c).status_code == 200
    assert "上げている" in send(c, again=True).json()["detail"]


def test_quota_error_is_explained(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    google.fail["/upload/youtube"] = httpx.Response(
        403, json={"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
    )
    with pytest.raises(youtube.YoutubeError, match="枠を使い切りました"):
        run_job(c)


def test_playlist_failure_keeps_upload(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    c.post("/api/youtube/playlists/load")
    configure(c, playlist_prediction="PL" + "x" * 16)
    send(c)
    google.fail["/playlistItems"] = httpx.Response(403, json={"error": {"message": "forbidden", "errors": []}})
    run_job(c)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "完了" and "再生リストに入れられませんでした" in item["note"]


def test_title_and_description_limits(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    assert send(c, title="あ" * 101).status_code == 409
    assert send(c, title="   ").status_code == 409
    assert send(c, description="あ" * 1700).status_code == 409  # 5000 バイトを超える
    assert send(c, privacy="secret").status_code == 422


def test_upload_needs_connection(yt):
    c, _ = yt
    configure(c)
    assert "つながっていません" in send(c).json()["detail"]


def test_failure_after_sending_needs_check_before_again(yt):
    # 送った後で切れたときは、上がっているかもしれない。確かめる印がないと、もう一度は上げない
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    google.raise_on["/upload/session/1"] = httpx.ReadError
    with pytest.raises(youtube.YoutubeError, match="Studio"):
        run_job(c)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "要確認" and "Studio" in item["note"]
    assert "確かめる" in send(c).json()["detail"]
    assert send(c, again=True).status_code == 200


def test_failure_before_sending_can_be_retried(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    google.raise_on["/upload/youtube/v3/videos"] = httpx.ConnectError
    with pytest.raises(youtube.YoutubeError):
        run_job(c)
    assert c.get("/api/videos/1/youtube").json()["uploads"][0]["status"] == "失敗"
    assert send(c).status_code == 200  # 送っていないので、そのままやり直せる


def test_template_with_nested_format_is_rejected(yt):
    c, _ = yt
    assert configure(c, title_template="{title:{date}}").status_code == 409
    assert configure(c, title_template="{title!r}").status_code == 409


def test_callback_error_text_is_not_passed_through(yt):
    c, _ = yt
    back = c.get(
        "/api/youtube/callback?error=%E5%81%BD%E3%81%AE%E6%96%87",
        headers={"Sec-Fetch-Site": "cross-site"},
        follow_redirects=False,
    )
    assert "%E5%81%BD" not in back.headers["location"]


def test_login_does_not_mix_other_scopes(yt):
    c, _ = yt
    url = c.get("/api/youtube/login", follow_redirects=False).headers["location"]
    assert "include_granted_scopes" not in url


def test_ffmpeg_does_not_get_secrets(monkeypatch):
    from app.video import render

    seen = {}
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "client-secret")
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: seen.update(k))
    render._run(["ffmpeg", "-version"])
    assert "YOUTUBE_CLIENT_SECRET" not in seen["env"] and "PATH" in seen["env"]


# ---- 待っている理由、進み具合、中止


def job_of_upload() -> models.Job:
    with models.Session() as s:
        return s.query(models.Job).filter_by(kind="youtube").order_by(models.Job.id.desc()).first()


def test_media_jobs_do_not_wait_behind_collection(env):
    from app import worker
    from app.status import JobStatus

    with models.Session.begin() as s:
        s.add(models.Job(kind="past", payload={"month": "2099-11"}, status=JobStatus.RUNNING))
        s.add(models.Job(kind="past", payload={"month": "2099-10"}))
        s.add(models.Job(kind="youtube", payload={"upload_id": 1}))
    with models.Session() as s:
        # 動画と YouTube は別の列で動く。収集の後ろで待たない
        assert worker.next_job(s, worker.MEDIA_KINDS).kind == "youtube"
        assert worker.next_job(s).kind == "past"


def test_waiting_upload_says_what_it_waits_for(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "待ち" and "worker" in item["detail"]
    with models.Session.begin() as s:
        s.add(models.Job(kind="video", payload={"video_id": 9}, status="処理中", progress="読み上げ（3/20）"))
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert "動画づくり" in item["detail"] and "読み上げ（3/20）" in item["detail"]


def test_old_worker_busy_with_other_job_is_explained(yt):
    import datetime as dt

    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    old = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=3)
    with models.Session.begin() as s:
        s.query(models.Job).filter_by(kind="youtube").update({"created": old})
        s.add(models.Job(kind="past", payload={}, status="処理中", progress="2021-03（15/24日目）"))
    detail = c.get("/api/videos/1/youtube").json()["uploads"][0]["detail"]
    assert "別の仕事" in detail and "2021-03（15/24日目）" in detail


def test_sending_reports_percent(yt, monkeypatch):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    monkeypatch.setattr(youtube, "CHUNK", 100)
    logs = []
    with models.Session() as s:
        upload_id = s.query(models.YoutubeUpload).one().id
    youtube.upload(upload_id, logs.append)
    assert any("100%" in line for line in logs) and any("%" in line and "100%" not in line for line in logs)


def test_cancel_while_waiting(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    reply = c.post("/api/youtube/uploads/1/cancel")
    assert reply.status_code == 200
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "中止"
    assert job_of_upload().status == "失敗"
    google.calls.clear()
    youtube.upload(1, lambda _: None)  # 万一 worker が受け取っても、送らない
    assert google.calls == []
    assert send(c).status_code == 200  # 送っていないので、そのままやり直せる


def test_cancel_while_sending_stops_the_upload(yt, monkeypatch):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    monkeypatch.setattr(youtube, "CHUNK", 100)

    def log(line):
        if "%" in line:  # 送っている途中で、中止を押した
            c.post("/api/youtube/uploads/1/cancel")

    with pytest.raises(youtube.YoutubeError, match="中止"):
        youtube.upload(1, log)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "中止" and not item["youtube_id"]


def test_cancel_of_frozen_upload_needs_check(yt):
    import datetime as dt

    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    old = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=youtube.FROZEN_MINUTES + 1)
    with models.Session.begin() as s:
        s.query(models.YoutubeUpload).update({"status": "上げています"})
        s.query(models.Job).filter_by(kind="youtube").update({"status": "処理中", "updated": old})
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["frozen"]
    c.post("/api/youtube/uploads/1/cancel")
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    # 送り終えていたかもしれないので、確かめてもらう
    assert item["status"] == "要確認" and job_of_upload().status == "失敗"


def test_cancel_finished_upload_is_refused(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    send(c)
    run_job(c)
    assert c.post("/api/youtube/uploads/1/cancel").status_code == 409


def test_video_of_the_script_before_the_edit_is_not_uploaded(yt):
    """台本を直したのに、直す前の動画を上げない（ADR 0022）。"""
    c, google = yt
    connect(c, google)
    configure(c)
    with models.Session.begin() as s:
        s.get(models.VideoRow, 1).script = {"title": "x", "scenes": {}, "pending": True}
    r = send(c)
    assert r.status_code == 409 and "作り直していません" in r.json()["detail"]
    with models.Session.begin() as s:
        s.get(models.VideoRow, 1).script = {"title": "x", "scenes": {}}
    assert send(c).status_code == 200


# ---- サムネイル（ADR 0015）


def picture(kind="PNG", size=(1280, 720), **extra) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, kind, **extra)
    return out.getvalue()


def put_thumbnail(c, data: bytes, video_id=1):
    return c.put(
        f"/api/videos/{video_id}/thumbnail", content=data, headers={"Content-Type": "application/octet-stream"}
    )


def ready(yt):
    c, google = yt
    connect(c, google)
    configure(c)
    return c, google


def thumbnail_calls(google) -> list[httpx.Request]:
    return [r for r in google.calls if r.url.path.endswith("/thumbnails/set")]


def test_thumbnail_is_set_after_upload(yt):
    c, google = ready(yt)
    assert c.get("/api/videos/1/youtube").json()["thumbnail"] == ""
    assert put_thumbnail(c, picture()).status_code == 200
    assert c.get("/api/videos/1/youtube").json()["thumbnail"] != ""
    assert not thumbnail_calls(google)  # 選んだだけでは、YouTube に送らない
    send(c)
    run_job(c)
    (call,) = thumbnail_calls(google)
    assert call.url.params["videoId"] == "vid12345678" and call.headers["content-type"] == "image/jpeg"
    assert call.content == c.get("/api/videos/1/thumbnail").content
    paths = google.paths()
    assert paths.index("/upload/session/1") < paths.index(call.url.path)
    assert c.get("/api/videos/1/youtube").json()["uploads"][0]["note"] == ""


def test_upload_without_thumbnail_does_not_call_thumbnail_api(yt):
    c, google = ready(yt)
    send(c)
    run_job(c)
    assert thumbnail_calls(google) == []


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WEBP"])
def test_thumbnail_is_resized_without_cropping_and_loses_metadata(yt, kind):
    c, _ = yt
    exif = Image.Exif()
    exif[0x010E] = "secret-place"
    assert put_thumbnail(c, picture(kind, (900, 900), exif=exif)).status_code == 200
    saved = c.get("/api/videos/1/thumbnail")
    assert saved.headers["content-type"] == "image/jpeg" and b"secret-place" not in saved.content
    assert len(saved.content) <= thumbnails.YOUTUBE_MAX_BYTES
    image = Image.open(io.BytesIO(saved.content))
    assert image.size == (1280, 720)
    assert max(image.getpixel((5, 360))) < 40 and image.getpixel((640, 5))[0] > 150  # 左右に余白、上下は切らない


def test_bad_thumbnails_are_refused(yt, monkeypatch):
    c, _ = yt
    assert "読めません" in put_thumbnail(c, b"<svg></svg>").json()["detail"]
    assert "読めません" in put_thumbnail(c, picture()[:200]).json()["detail"]  # 途中で切れた画像
    assert "読めません" in put_thumbnail(c, picture("GIF")).json()["detail"]
    assert "小さすぎます" in put_thumbnail(c, picture(size=(639, 360))).json()["detail"]
    assert put_thumbnail(c, picture(size=(640, 360))).status_code == 200
    monkeypatch.setattr(thumbnails, "MAX_PIXELS", 1280 * 720 - 1)
    assert "大きすぎます" in put_thumbnail(c, picture()).json()["detail"]
    monkeypatch.setattr(thumbnails, "MAX_BYTES", 10)
    assert "大きすぎます" in put_thumbnail(c, picture()).json()["detail"]
    assert put_thumbnail(c, picture(), video_id=99).status_code == 404


def test_thumbnail_can_be_removed(yt):
    c, _ = yt
    put_thumbnail(c, picture())
    assert c.delete("/api/videos/1/thumbnail").status_code == 200
    assert c.get("/api/videos/1/thumbnail").status_code == 404
    assert c.delete("/api/videos/1/thumbnail").status_code == 200


def test_thumbnail_is_not_changed_while_uploading(yt):
    # 確かめて押した後に、別の画像へ入れ替わらない
    c, _ = ready(yt)
    put_thumbnail(c, picture())
    send(c)
    assert put_thumbnail(c, picture()).status_code == 409
    assert c.delete("/api/videos/1/thumbnail").status_code == 409


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(403, json={"error": {"message": "forbidden", "errors": []}}),
        httpx.Response(200, text="JSONではない答え"),
    ],
)
def test_thumbnail_failure_keeps_upload(yt, reply):
    # 動画はもう上がっている。「失敗」にすると、もう一度押して2本上がるおそれがある
    c, google = ready(yt)
    put_thumbnail(c, picture())
    send(c)
    google.fail["/thumbnails/set"] = reply
    run_job(c)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "完了" and item["youtube_id"] == "vid12345678"
    assert "サムネイルを設定できませんでした" in item["note"]


def test_unreadable_playlist_reply_keeps_upload(yt):
    c, google = ready(yt)
    c.post("/api/youtube/playlists/load")
    configure(c, playlist_prediction="PL" + "x" * 16)
    send(c)
    google.fail["/playlistItems"] = httpx.Response(200, text="JSONではない答え")
    run_job(c)
    item = c.get("/api/videos/1/youtube").json()["uploads"][0]
    assert item["status"] == "完了" and "再生リストに入れられませんでした" in item["note"]


def test_upload_page_knows_which_video_it_shows(yt):
    # 動画の詳細の画面は、動画の番号だけで開く。どの動画かが分かるものを返す
    c, _ = yt
    video = c.get("/api/videos/1/youtube").json()["video"]
    assert video["id"] == 1 and video["plan_id"] == 1 and video["date"] == "2099-12-06"
    assert video["results"] is False and video["file"] is True and video["created"]
    with models.Session.begin() as s:
        s.get(models.VideoRow, 1).file = "消えた.mp4"
    assert c.get("/api/videos/1/youtube").json()["video"]["file"] is False
    assert c.get("/api/videos/99/youtube").status_code == 404
