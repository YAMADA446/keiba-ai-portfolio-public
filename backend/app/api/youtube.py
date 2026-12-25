"""YouTube へのアップと、その設定の API（ADR 0012）。上げるのは、利用者が押したときだけ。"""

from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.models import Session, VideoRow
from app.services import thumbnails, videos, youtube

router = APIRouter(prefix="/api")
Privacy = Literal["private", "unlisted", "public"]


class SettingsIn(BaseModel):
    channel_id: str = Field("", max_length=64)
    title_template: str = Field("{title}", max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=100)
    privacy: Privacy = "private"
    category: str = Field("17", max_length=4)
    playlist_prediction: str = Field("", max_length=64)
    playlist_results: str = Field("", max_length=64)


class PlaylistIn(BaseModel):
    title: str = Field(max_length=150)
    privacy: Privacy = "private"


class UploadIn(BaseModel):
    title: str = Field(max_length=300)
    description: str = Field(max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=100)
    privacy: Privacy = "private"
    category: str = Field("17", max_length=4)
    playlist_id: str = Field("", max_length=64)
    confirm: Literal[True]  # 画面で「上げる」を確かめたしるし。ないと受け付けない
    again: bool = False  # 上げ済みの動画を、もう一度上げる


def _fail(error: youtube.YoutubeError):
    raise HTTPException(409, str(error)) from error


@router.get("/youtube")
def status():
    with Session.begin() as session:
        return youtube.status(session)


@router.put("/youtube/settings")
def save(body: SettingsIn):
    with Session.begin() as session:
        try:
            youtube.save_settings(session, body.model_dump())
        except youtube.YoutubeError as error:
            _fail(error)
        return youtube.status(session)


@router.get("/youtube/login")
def login():
    try:
        return RedirectResponse(youtube.login_url())
    except youtube.YoutubeError as error:
        return RedirectResponse(f"/youtube?error={quote(str(error))}")


@router.get("/youtube/callback")
def callback(state: str = "", code: str = "", error: str = ""):
    """Google から戻ってくる所。state と PKCE で、この画面から始めた手続きだけを受け付ける。"""
    if error or not code:
        # Google の言葉をそのまま画面に載せない（ほかのサイトから文を差し込まれないように）
        why = "許可されませんでした" if error == "access_denied" else "つなぐ手続きが終わりませんでした"
        return RedirectResponse(f"/youtube?error={quote(why)}")
    try:
        youtube.finish_login(state, code)
    except youtube.YoutubeError as failure:
        return RedirectResponse(f"/youtube?error={quote(str(failure))}")
    return RedirectResponse("/youtube?connected=1")


@router.post("/youtube/disconnect")
def disconnect():
    youtube.disconnect()
    return {"ok": True}


@router.post("/youtube/playlists/load")
def load_playlists():
    with Session.begin() as session:
        try:
            youtube.load_playlists(session)
        except youtube.YoutubeError as error:
            _fail(error)
        return youtube.status(session)


@router.post("/youtube/playlists")
def create_playlist(body: PlaylistIn):
    with Session.begin() as session:
        try:
            youtube.create_playlist(session, body.title, body.privacy)
        except youtube.YoutubeError as error:
            _fail(error)
        return youtube.status(session)


@router.get("/videos/{video_id}/youtube")
def draft(video_id: int):
    with Session.begin() as session:
        video = session.get(VideoRow, video_id)
        if not video:
            raise HTTPException(404, "見つかりません")
        return {
            "video": youtube.summary(session, video),
            "draft": youtube.draft(session, video),
            "post": videos.post_facts(session, video),
            "thumbnail": thumbnails.version(video),
            "uploads": youtube.uploads_of(session, video_id),
        }


def _changeable(session, video_id: int) -> VideoRow:
    """サムネイルを変えてよい動画。上げるボタンと重ならないよう、行を押さえる。"""
    video = session.get(VideoRow, video_id, with_for_update=True)
    if not video:
        raise HTTPException(404, "見つかりません")
    try:
        youtube.check_not_uploading(session, video)
    except youtube.YoutubeError as error:
        _fail(error)
    return video


@router.get("/videos/{video_id}/thumbnail")
def thumbnail(video_id: int):
    with Session() as session:
        video = session.get(VideoRow, video_id)
    path = thumbnails.file_of(video) if video else None
    if not path:
        raise HTTPException(404, "サムネイルがありません")
    return FileResponse(path, media_type="image/jpeg")


@router.put("/videos/{video_id}/thumbnail")
def set_thumbnail(video_id: int, image: Annotated[bytes, Body(media_type="application/octet-stream")]):
    """サムネイルの画像を受け取る（本文は画像そのもの）。YouTube へは、動画を上げるときに送る。"""
    with Session.begin() as session:
        video = _changeable(session, video_id)
        try:
            thumbnails.save(video, image)
        except thumbnails.BadImage as error:
            raise HTTPException(422, str(error)) from error
        return {"thumbnail": thumbnails.version(video)}


@router.delete("/videos/{video_id}/thumbnail")
def remove_thumbnail(video_id: int):
    with Session.begin() as session:
        thumbnails.remove(_changeable(session, video_id))
        return {"ok": True}


@router.post("/videos/{video_id}/youtube")
def upload(video_id: int, body: UploadIn):
    with Session.begin() as session:
        video = session.get(VideoRow, video_id, with_for_update=True)  # 二重に押しても、1つだけ
        if not video:
            raise HTTPException(404, "見つかりません")
        try:
            return {"id": youtube.start(session, video, body.model_dump(), body.again).id}
        except youtube.YoutubeError as error:
            _fail(error)


@router.post("/youtube/uploads/{upload_id}/cancel")
def cancel(upload_id: int):
    """上げるのを中止する。待っていればすぐ止め、送っていれば worker に止めてもらう。"""
    with Session.begin() as session:
        try:
            return {"status": youtube.cancel(session, upload_id)}
        except youtube.YoutubeError as error:
            _fail(error)
