"""YouTube へのアップ（ADR 0012）。YouTube Data API v3 を、OAuth でつないだ1つのチャンネルにだけ使う。

- 上げるのは、利用者が画面で押したときだけ。既定の公開範囲は「非公開」。公開は利用者が YouTube Studio で行う
- 上げる直前に、つないだアカウントのチャンネルが、設定のチャンネルと同じかを確かめる。違えば上げない
- 秘密の値：クライアントの ID と secret は環境変数（.env）、更新用のトークンはファイル（YOUTUBE_TOKEN_FILE）。
  DB・画面・ログには出さない
- 料金はかからない（Google Cloud の無料の枠）。枠を超えると、その日は上げられない
"""

import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import string
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DayPlan, Job, VideoRow, YoutubeSettings, YoutubeUpload
from app.status import JobStatus
from app.video.cards import japanese_date

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
SCOPE = "https://www.googleapis.com/auth/youtube"  # アップと再生リストの読み書き
PRIVACY = {"private": "非公開", "unlisted": "限定公開", "public": "公開"}
PLACEHOLDERS = {"title", "date", "kind"}
CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{22}")
PLAYLIST_ID = re.compile(r"[0-9A-Za-z_-]{10,64}")
MAX_TITLE, MAX_DESCRIPTION_BYTES, MAX_TAGS = 100, 5000, 500  # YouTube の上限
STATE_SECONDS = 600
CHECK_STUDIO = "YouTube Studio で上がっていないか確かめてください"
CHUNK = 1024 * 1024  # 送る単位（進み具合と中止の確かめは、この単位ごと）
FROZEN_MINUTES = 5  # 「上げています」のまま、この間なにも進まなければ、止まっているとみなす
CANCELLING, CANCELLED = "中止中", "中止"
JOB_NAMES = {
    "past": "過去の結果の収集",
    "collect": "収集",
    "day": "1日分の一覧",
    "odds": "オッズ",
    "ticket_odds": "買い目のオッズ",
    "results": "結果",
}


class YoutubeError(RuntimeError):
    """画面にそのまま出せる説明。"""


class Cancelled(YoutubeError):
    """利用者が中止した。"""


class MaybeSent(YoutubeError):
    """動画を送り始めた後で失敗した。上がっているかもしれないので、確かめてもらう。"""


# ---- 設定（環境変数とトークン）


def client_id() -> str:
    return os.getenv("YOUTUBE_CLIENT_ID", "")


def client_secret() -> str:
    return os.getenv("YOUTUBE_CLIENT_SECRET", "")


def redirect_uri() -> str:
    return os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8080/api/youtube/callback")


def token_file() -> Path:
    return Path(os.getenv("YOUTUBE_TOKEN_FILE", "/data/youtube/token.json"))


def configured() -> bool:
    return bool(client_id() and client_secret())


def load_token() -> dict | None:
    path = token_file()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def save_token(token: dict) -> None:
    """持ち主だけが読めるファイルに書く。"""
    path = token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.chmod(0o600)
    tmp.write_text(json.dumps(token), encoding="utf-8")
    tmp.replace(path)


def _client(timeout: float = 60) -> httpx.Client:
    return httpx.Client(timeout=timeout)


# ---- つなぐ（OAuth。PKCE と state で、ほかのサイトからのなりすましを防ぐ）

_states: dict[str, tuple[str, float]] = {}  # state → (code_verifier, 期限)。API は1つの処理で動く


def login_url() -> str:
    if not configured():
        raise YoutubeError(
            "YOUTUBE_CLIENT_ID と YOUTUBE_CLIENT_SECRET が .env にありません。docs/youtube.md を見てください"
        )
    now = time.time()
    for key in [k for k, (_, until) in _states.items() if until < now]:
        del _states[key]
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    _states[state] = (verifier, now + STATE_SECONDS)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = dict(
        client_id=client_id(),
        redirect_uri=redirect_uri(),
        response_type="code",
        scope=SCOPE,
        access_type="offline",
        prompt="consent",
        state=state,
        code_challenge=challenge,
        code_challenge_method="S256",
    )
    return f"{AUTH_URL}?{urlencode(query)}"


def finish_login(state: str, code: str, client: httpx.Client | None = None) -> dict:
    """Google から戻ってきたときに呼ぶ。トークンを保存し、つないだチャンネルを返す。"""
    entry = _states.pop(state, None)
    if not entry or entry[1] < time.time():
        raise YoutubeError("つなぐ手続きの期限が切れたか、この画面から始めたものではありません。もう一度押してください")
    client = client or _client()
    reply = _post(
        client,
        TOKEN_URL,
        data=dict(
            code=code,
            client_id=client_id(),
            client_secret=client_secret(),
            redirect_uri=redirect_uri(),
            grant_type="authorization_code",
            code_verifier=entry[0],
        ),
    )
    refresh = reply.get("refresh_token")
    if not refresh:
        raise YoutubeError(
            "更新用のトークンを受け取れませんでした。Google アカウントの設定でアクセスを外してから、もう一度つないでください"
        )
    channel = my_channel(client, reply["access_token"])
    save_token({"refresh_token": refresh, "channel_id": channel["id"], "channel_title": channel["title"]})
    return channel


def disconnect(client: httpx.Client | None = None) -> None:
    token = load_token()
    if token:
        with contextlib.suppress(httpx.HTTPError):  # 取り消せなくても、手元のトークンは消す
            (client or _client()).post(REVOKE_URL, data={"token": token["refresh_token"]})
    token_file().unlink(missing_ok=True)


def access_token(client: httpx.Client) -> str:
    token = load_token()
    if not token:
        raise YoutubeError("YouTube とつながっていません。「YouTube」の画面でつないでください")
    try:
        reply = _post(
            client,
            TOKEN_URL,
            data=dict(
                refresh_token=token["refresh_token"],
                client_id=client_id(),
                client_secret=client_secret(),
                grant_type="refresh_token",
            ),
        )
    except YoutubeError as error:
        raise YoutubeError(
            f"YouTube とのつながりが切れました。「YouTube」の画面でつなぎ直してください（{error}）"
        ) from error
    return reply["access_token"]


def _post(client: httpx.Client, url: str, **kwargs) -> dict:
    try:
        response = client.post(url, **kwargs)
    except httpx.HTTPError as error:
        raise YoutubeError(f"Google につながりません：{type(error).__name__}") from error
    if response.status_code >= 400:
        raise YoutubeError(_reason(response))
    try:
        return response.json()
    except ValueError as error:
        raise YoutubeError("Google の答えを読めませんでした") from error


def _reason(response: httpx.Response) -> str:
    """Google の答えから、理由だけを取り出す（トークンは出さない）。"""
    try:
        body = response.json()
    except ValueError:
        return f"Google の答え {response.status_code}"
    error = body.get("error")
    if isinstance(error, dict):
        reasons = [e.get("reason", "") for e in error.get("errors", [])]
        if "quotaExceeded" in reasons or "uploadLimitExceeded" in reasons:
            return "今日の YouTube の枠を使い切りました。明日もう一度押してください"
        return f"{error.get('message', '')}（{response.status_code}）"
    return f"{error}：{body.get('error_description', '')}（{response.status_code}）"


def _get(client: httpx.Client, access: str, path: str, params: dict) -> dict:
    try:
        response = client.get(f"{API}/{path}", params=params, headers={"Authorization": f"Bearer {access}"})
    except httpx.HTTPError as error:
        raise YoutubeError(f"YouTube につながりません：{type(error).__name__}") from error
    if response.status_code >= 400:
        raise YoutubeError(_reason(response))
    return response.json()


def my_channel(client: httpx.Client, access: str) -> dict:
    items = _get(client, access, "channels", {"part": "snippet", "mine": "true"}).get("items", [])
    if not items:
        raise YoutubeError("このアカウントには YouTube のチャンネルがありません")
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}


# ---- 設定（DB）


def settings(session: Session) -> YoutubeSettings:
    row = session.get(YoutubeSettings, 1)
    if row is None:
        row = YoutubeSettings(id=1)
        session.add(row)
        session.flush()
    return row


def check_template(template: str) -> str:
    template = template.strip()
    try:
        fields = [(name, spec, conv) for _, name, spec, conv in string.Formatter().parse(template) if name is not None]
    except ValueError as error:
        raise YoutubeError(f"基本タイトルの {{ }} の書き方が正しくありません：{error}") from error
    if any(spec or conv for _, spec, conv in fields):
        raise YoutubeError("基本タイトルの { } の中には、title・date・kind の名前だけを書きます（: や ! は使えません）")
    names = {name for name, _, _ in fields}
    if names - PLACEHOLDERS:
        raise YoutubeError(
            f"基本タイトルで使えるのは {{title}} {{date}} {{kind}} だけです（{', '.join(sorted(names - PLACEHOLDERS))}）"
        )
    if not template:
        raise YoutubeError("基本タイトルが空です")
    return template


def check_tags(tags: list[str]) -> list[str]:
    out = []
    for tag in tags:
        tag = tag.strip().lstrip("#")
        if tag and tag not in out:
            if "<" in tag or ">" in tag or "," in tag:
                raise YoutubeError(f"タグに < > , は使えません：{tag}")
            out.append(tag)
    # 空白を含むタグは、YouTube が引用符を付けて数える
    if sum(len(t) + (2 if " " in t else 0) for t in out) + max(len(out) - 1, 0) > MAX_TAGS:
        raise YoutubeError(f"タグが長すぎます（合わせて{MAX_TAGS}文字まで）")
    return out


def save_settings(session: Session, values: dict) -> YoutubeSettings:
    row = settings(session)
    channel = values["channel_id"].strip()
    if channel and not CHANNEL_ID.fullmatch(channel):
        raise YoutubeError("チャンネル ID は UC で始まる24文字です（YouTube Studio の URL の channel/ の後ろ）")
    if values["privacy"] not in PRIVACY:
        raise YoutubeError("公開範囲が正しくありません")
    if not values["category"].isdigit():
        raise YoutubeError("カテゴリは番号で書きます（スポーツは 17）")
    known = {p["id"] for p in row.playlists}
    for key in ("playlist_prediction", "playlist_results"):
        if values[key] and values[key] not in known:
            raise YoutubeError("再生リストは、チャンネルから読み込んだものから選んでください")
    row.channel_id = channel
    row.title_template = check_template(values["title_template"])
    row.tags = check_tags(values["tags"])
    row.privacy, row.category = values["privacy"], values["category"]
    row.playlist_prediction, row.playlist_results = values["playlist_prediction"], values["playlist_results"]
    return row


def _connected_channel(row: YoutubeSettings) -> dict:
    """つないだチャンネルが、設定のチャンネルと同じかを確かめる（トークンに記録したもの）。"""
    token = load_token()
    if not token:
        raise YoutubeError("YouTube とつながっていません。「YouTube」の画面でつないでください")
    if not row.channel_id:
        raise YoutubeError("上げるチャンネルの ID を「YouTube」の画面で決めてください")
    if token["channel_id"] != row.channel_id:
        raise YoutubeError(f"つないだチャンネル（{token['channel_title']}）は、設定のチャンネルと違います。上げません")
    return token


def load_playlists(session: Session, client: httpx.Client | None = None) -> list[dict]:
    """チャンネルの再生リストを読み込んで、設定に残す。"""
    row = settings(session)
    _connected_channel(row)
    client = client or _client()
    access = access_token(client)
    found, page = [], None
    while True:
        params = {"part": "snippet,status", "mine": "true", "maxResults": "50"}
        if page:
            params["pageToken"] = page
        reply = _get(client, access, "playlists", params)
        found += [
            {"id": p["id"], "title": p["snippet"]["title"], "privacy": p.get("status", {}).get("privacyStatus", "")}
            for p in reply.get("items", [])
        ]
        page = reply.get("nextPageToken")
        if not page or len(found) >= 500:
            break
    row.playlists = found
    known = {p["id"] for p in found}
    if row.playlist_prediction not in known:
        row.playlist_prediction = ""
    if row.playlist_results not in known:
        row.playlist_results = ""
    return found


def create_playlist(session: Session, title: str, privacy: str, client: httpx.Client | None = None) -> dict:
    row = settings(session)
    _connected_channel(row)
    title = title.strip()
    if not title or len(title) > 150 or "<" in title or ">" in title:
        raise YoutubeError("再生リストの名前は1〜150文字で、< > は使えません")
    if privacy not in PRIVACY:
        raise YoutubeError("公開範囲が正しくありません")
    client = client or _client()
    access = access_token(client)
    body = {"snippet": {"title": title}, "status": {"privacyStatus": privacy}}
    made = _post(
        client,
        f"{API}/playlists",
        params={"part": "snippet,status"},
        json=body,
        headers={"Authorization": f"Bearer {access}"},
    )
    item = {"id": made["id"], "title": title, "privacy": privacy}
    row.playlists = [*row.playlists, item]
    return item


# ---- 上げる内容


def _plain(text: str) -> str:
    """YouTube は題名と説明欄に < > を使えない。全角に置き換える。"""
    return text.replace("<", "＜").replace(">", "＞")


def check_title(title: str) -> str:
    title = _plain(" ".join(title.split()))
    if not title:
        raise YoutubeError("題名が空です")
    if len(title) > MAX_TITLE:
        raise YoutubeError(f"題名が長すぎます（{len(title)}文字。{MAX_TITLE}文字まで）")
    return title


def check_description(text: str) -> str:
    text = _plain(text)
    if len(text.encode("utf-8")) > MAX_DESCRIPTION_BYTES:
        raise YoutubeError("説明欄が長すぎます（YouTube の上限は 5000 バイト）")
    return text


def fill_title(template: str, title: str, date: str, kind: str) -> str:
    return template.format(title=japanese_date(title), date=japanese_date(date), kind=kind)


def summary(session: Session, video: VideoRow) -> dict:
    """動画の詳細の画面の「YouTube に上げる」に渡す、どの動画かの説明。"""
    from app.services import videos

    return dict(
        id=video.id,
        plan_id=video.plan_id,
        date=session.get(DayPlan, video.plan_id).date,
        results=video.results,
        kind=video.kind,
        file=videos.file_of(video) is not None,
        created=_aware(video.created).isoformat(timespec="minutes"),
    )


def draft(session: Session, video: VideoRow) -> dict:
    """アップの入力欄に最初に入れる値。設定（基本タイトル・タグ・再生リスト）から作る。"""
    row = settings(session)
    plan = session.get(DayPlan, video.plan_id)
    return dict(
        title=fill_title(row.title_template, video.title, plan.date, video.kind)[:MAX_TITLE],
        description=japanese_date(_plain(video.description)),
        tags=list(row.tags),
        privacy=row.privacy,
        category=row.category,
        playlist_id=row.playlist_results if video.results else row.playlist_prediction,
        channel_id=row.channel_id,
    )


ACTIVE_UPLOAD = ("待ち", "上げています", "中止中")


def check_not_uploading(session: Session, video: VideoRow) -> None:
    """確かめて押した後に、中身（サムネイル）が入れ替わらないようにする。"""
    if session.scalars(
        select(YoutubeUpload).where(YoutubeUpload.video_id == video.id, YoutubeUpload.status.in_(ACTIVE_UPLOAD))
    ).first():
        raise YoutubeError("この動画は、今 YouTube へ上げているところです。終わってから変えてください")


def start(session: Session, video: VideoRow, values: dict, again: bool = False) -> YoutubeUpload:
    """利用者が押したときだけ呼ぶ。中身を検査し、worker の仕事を作る。"""
    from app.services import videos

    row = settings(session)
    _connected_channel(row)
    if not videos.file_of(video):
        raise YoutubeError("動画のファイルがありません。先に動画を作ってください")
    if videos.is_pending(video):  # 直す前の（間違ったままの）動画を上げない
        raise YoutubeError(
            "台本を直した後、動画をまだ作り直していません。「動画だけ作り直す」が終わってから上げてください"
        )
    earlier = session.scalars(select(YoutubeUpload).where(YoutubeUpload.video_id == video.id)).all()
    if any(u.status in ACTIVE_UPLOAD for u in earlier):
        raise YoutubeError("この動画は、今 YouTube へ上げているところです")
    if any(u.status == "完了" for u in earlier) and not again:
        raise YoutubeError(
            "この動画は、もう YouTube に上げてあります。もう一度上げるなら、確かめる欄に印を付けてください"
        )
    if any(u.status == "要確認" for u in earlier) and not again:
        raise YoutubeError(
            "前回、動画を送った後で切れました。YouTube Studio で上がっていないか確かめてから、確かめる欄に印を付けてください"
        )
    if values["privacy"] not in PRIVACY:
        raise YoutubeError("公開範囲が正しくありません")
    playlist = values.get("playlist_id", "")
    if playlist and playlist not in {p["id"] for p in row.playlists}:
        raise YoutubeError("再生リストは、チャンネルから読み込んだものから選んでください")
    if not str(values.get("category", row.category)).isdigit():
        raise YoutubeError("カテゴリは番号で書きます")
    upload = YoutubeUpload(
        video_id=video.id,
        channel_id=row.channel_id,
        title=check_title(values["title"]),
        description=check_description(values["description"]),
        tags=check_tags(values["tags"]),
        privacy=values["privacy"],
        category=str(values.get("category", row.category)),
        playlist_id=playlist,
    )
    session.add(upload)
    session.flush()
    session.add(Job(kind="youtube", payload={"upload_id": upload.id}))
    return upload


# ---- 上げる（worker）


def upload(upload_id: int, log: Callable[[str], None], client: httpx.Client | None = None) -> None:
    from app.models import Session as SessionFactory
    from app.services import thumbnails, videos

    with SessionFactory.begin() as session:
        item = session.get(YoutubeUpload, upload_id, with_for_update=True)
        if item.status in (CANCELLING, CANCELLED):  # 待っている間に中止された。送らない
            item.status = CANCELLED
            return
        stale = item.status != "待ち"
        if stale:
            # 途中で止まった仕事をやり直すと、同じ動画が2本上がるおそれがある。確かめてもらう
            item.status = "失敗"
            item.note = (
                "前回、上げる途中で止まりました。YouTube Studio で上がっていないか確かめてから、もう一度押してください"
            )
            note = item.note
    if stale:
        raise YoutubeError(note)
    with SessionFactory.begin() as session:
        item = session.get(YoutubeUpload, upload_id, with_for_update=True)
        item.status = "上げています"
        meta = dict(
            title=item.title,
            description=item.description,
            tags=item.tags,
            privacy=item.privacy,
            category=item.category,
            playlist=item.playlist_id,
            channel=item.channel_id,
        )
        video = session.get(VideoRow, item.video_id)
        path, thumbnail = videos.file_of(video), thumbnails.file_of(video)

    def cancelled() -> bool:
        with SessionFactory() as session:
            return session.get(YoutubeUpload, upload_id).status == CANCELLING

    try:
        youtube_id, note = _send(meta, path, log, client or _client(timeout=3600), cancelled, thumbnail)
    except Exception as error:
        with SessionFactory.begin() as session:
            item = session.get(YoutubeUpload, upload_id)
            if isinstance(error, Cancelled):
                item.status = CANCELLED
            else:
                item.status = "要確認" if isinstance(error, MaybeSent) else "失敗"
            item.note = str(error) if isinstance(error, YoutubeError) else type(error).__name__
        raise
    with SessionFactory.begin() as session:
        item = session.get(YoutubeUpload, upload_id)
        item.status, item.youtube_id, item.note = "完了", youtube_id, note


def _chunks(path: Path, size: int, log: Callable[[str], None], cancelled: Callable[[], bool]):
    """動画を少しずつ送る。送るたびに進み具合を記録し、中止を頼まれていれば送るのをやめる。"""
    sent, started, last = 0, time.monotonic(), -1.0
    with path.open("rb") as f:
        while block := f.read(CHUNK):
            if cancelled():
                raise Cancelled("中止しました。YouTube には何も残りません（送り終える前に止めたため）")
            yield block
            sent += len(block)
            now = time.monotonic()
            if now - last >= 2 or sent == size:  # 2秒に1回と、送り終えたとき
                last = now
                speed = sent / max(now - started, 0.001) / 1_000_000
                log(
                    f"動画を送っています {sent * 100 // size}%（{sent / 1_000_000:.1f} / {size / 1_000_000:.1f}MB、{speed:.1f}MB/秒）"
                )


def _send(
    meta: dict,
    path: Path | None,
    log: Callable[[str], None],
    client: httpx.Client,
    cancelled: Callable[[], bool] = lambda: False,
    thumbnail: Path | None = None,
) -> tuple[str, str]:
    if path is None:
        raise YoutubeError("動画のファイルがありません")
    picture = thumbnail.read_bytes() if thumbnail else None  # 読めないなら、動画を送る前に止める
    log("YouTube とのつながりを確かめています（Google に問い合わせ中）")
    access = access_token(client)
    channel = my_channel(client, access)
    if channel["id"] != meta["channel"]:
        raise YoutubeError(f"つないだチャンネル（{channel['title']}）は、上げる先のチャンネルと違います。上げません")
    auth = {"Authorization": f"Bearer {access}"}
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "categoryId": meta["category"],
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": {"privacyStatus": meta["privacy"], "selfDeclaredMadeForKids": False, "embeddable": True},
    }
    size = path.stat().st_size
    log("アップの準備をしています（YouTube に送り先を作ってもらっています）")
    try:
        start = client.post(
            UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            json=body,
            headers={**auth, "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
        )
    except httpx.HTTPError as error:
        raise YoutubeError(f"YouTube につながりません：{type(error).__name__}") from error
    if start.status_code >= 400 or "location" not in start.headers:
        raise YoutubeError(_reason(start))
    if cancelled():
        raise Cancelled("中止しました。YouTube には何も残りません")
    log(f"動画を送っています 0%（0.0 / {size / 1_000_000:.1f}MB）")
    try:
        sent = client.put(
            start.headers["location"],
            content=_chunks(path, size, log, cancelled),
            headers={**auth, "Content-Type": "video/mp4", "Content-Length": str(size)},
        )
    except httpx.HTTPError as error:
        # 送り終えた後の答えを受け取れなかっただけかもしれない
        raise MaybeSent(f"動画を送る途中か、送った後で切れました（{type(error).__name__}）。{CHECK_STUDIO}") from error
    if sent.status_code >= 400:
        raise YoutubeError(_reason(sent))
    try:
        youtube_id = sent.json()["id"]
    except (ValueError, KeyError, TypeError) as error:
        raise MaybeSent(f"送った後の YouTube の答えを読めませんでした。{CHECK_STUDIO}") from error
    # ここから先は、失敗しても動画は上がっている。「失敗」にせず、できなかったことを書き残す
    notes = []
    if picture:
        log("サムネイルを設定しています")
        try:
            _post(
                client,
                THUMBNAIL_URL,
                params={"videoId": youtube_id, "uploadType": "media"},
                content=picture,
                headers={**auth, "Content-Type": "image/jpeg"},
            )
        except YoutubeError as error:
            notes.append(
                f"動画は上げましたが、サムネイルを設定できませんでした：{error}。YouTube Studio で設定してください"
                "（電話番号の確認が済んでいないチャンネルでは、設定できません）"
            )
    if meta["playlist"]:
        log("再生リストに入れています")
        try:
            _post(
                client,
                f"{API}/playlistItems",
                params={"part": "snippet"},
                json={
                    "snippet": {
                        "playlistId": meta["playlist"],
                        "resourceId": {"kind": "youtube#video", "videoId": youtube_id},
                    }
                },
                headers=auth,
            )
        except YoutubeError as error:
            notes.append(f"動画は上げましたが、再生リストに入れられませんでした：{error}")
    return youtube_id, "／".join(notes)


# ---- 画面へ


def status(session: Session) -> dict:
    row = settings(session)
    token = load_token()
    return dict(
        configured=configured(),
        connected=token is not None,
        channel={"id": token["channel_id"], "title": token["channel_title"]} if token else None,
        matches=bool(token and row.channel_id and token["channel_id"] == row.channel_id),
        redirect_uri=redirect_uri(),
        settings=dict(
            channel_id=row.channel_id,
            title_template=row.title_template,
            tags=row.tags,
            privacy=row.privacy,
            category=row.category,
            playlists=row.playlists,
            playlist_prediction=row.playlist_prediction,
            playlist_results=row.playlist_results,
        ),
    )


def _minutes_since(when) -> float:
    if when.tzinfo is None:  # SQLite（テスト）は時刻帯を持たない
        when = when.replace(tzinfo=UTC)
    return (datetime.now(UTC) - when).total_seconds() / 60


def _waiting_for(session: Session, job: Job | None) -> str:
    """待っている仕事が、何を待っているか。"""
    if job is None:
        return ""
    ahead = session.scalars(
        select(Job)
        .where(Job.kind.in_(("video", "youtube")), Job.status == JobStatus.RUNNING, Job.id != job.id)
        .order_by(Job.id)
    ).first()
    if ahead is not None:
        what = "動画づくり" if ahead.kind == "video" else "別の動画のアップ"
        return f"順番待ち：{what}が終わると始まります（{ahead.progress or '処理中'}）"
    minutes = _minutes_since(job.created)
    other = session.scalars(
        select(Job).where(Job.status == JobStatus.RUNNING, Job.kind.not_in(("video", "youtube")))
    ).first()
    if other is not None and minutes >= 1:
        # 動画の列を持たない古い worker では、ほかの仕事の後ろで待つ
        return (
            f"順番待ち：worker が別の仕事（{JOB_NAMES.get(other.kind, other.kind)}：{other.progress or '処理中'}）をしています（{int(minutes)}分）。"
            "worker を起動し直すと、動画とアップは別の列で動きます"
        )
    if minutes >= 1:
        return (
            f"worker が受け取っていません（{int(minutes)}分）。worker が動いているか、「処理の状況」で確かめてください"
        )
    return "worker が受け取るのを待っています"


def uploads_of(session: Session, video_id: int) -> list[dict]:
    rows = session.scalars(
        select(YoutubeUpload).where(YoutubeUpload.video_id == video_id).order_by(YoutubeUpload.id.desc())
    )
    out = []
    for u in rows:
        job = _job_of(session, u.id)
        live = job is not None and job.status in (JobStatus.WAITING, JobStatus.RUNNING)
        idle = _minutes_since(job.updated) if live else 0.0
        frozen = u.status in ("上げています", CANCELLING) and idle >= FROZEN_MINUTES
        if u.status == "待ち":
            detail = _waiting_for(session, job)
        elif u.status == "上げています":
            detail = job.progress if live else ""
            if frozen:
                detail = f"{int(idle)}分、進んでいません。止まっているかもしれません（{detail}）"
        elif u.status == CANCELLING:
            detail = "中止を伝えました。worker が止めるのを待っています"
        else:
            detail = ""
        out.append(
            dict(
                id=u.id,
                status=u.status,
                detail=detail,
                frozen=frozen,
                note=u.note,
                title=u.title,
                privacy=PRIVACY.get(u.privacy, u.privacy),
                youtube_id=u.youtube_id,
                created=_aware(u.created).isoformat(timespec="minutes"),
                can_cancel=u.status in ("待ち", "上げています", CANCELLING),
            )
        )
    return out


def _aware(when):
    return when.replace(tzinfo=UTC) if when.tzinfo is None else when


def cancel(session: Session, upload_id: int) -> str:
    """中止する。待っているなら、すぐ止める。送っているなら、worker に止めてもらう。"""
    item = session.get(YoutubeUpload, upload_id, with_for_update=True)
    if item is None:
        raise YoutubeError("見つかりません")
    job = _job_of(session, upload_id)
    running = job is not None and job.status == JobStatus.RUNNING
    if item.status == "待ち" and not running:
        item.status, item.note = CANCELLED, "上げる前に中止しました"
        if job is not None:
            job.status, job.error = JobStatus.FAILED, "中止しました"
        return item.status
    if item.status in ("待ち", "上げています", CANCELLING):
        if running and _minutes_since(job.updated) >= FROZEN_MINUTES:
            # worker が応えない。送り終えていたかもしれないので、確かめてもらう
            item.status = "要確認"
            item.note = f"止まっていたため中止しました。{CHECK_STUDIO}"
            job.status, job.error = JobStatus.FAILED, "止まっていたため中止しました"
            return item.status
        item.status = CANCELLING
        return item.status
    raise YoutubeError(f"「{item.status}」の記録は中止できません")


def _job_of(session: Session, upload_id: int) -> Job | None:
    for job in session.scalars(select(Job).where(Job.kind == "youtube").order_by(Job.id.desc())):
        if job.payload.get("upload_id") == upload_id:
            return job
    return None
