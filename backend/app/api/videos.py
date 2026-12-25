"""1日の予想を解説する動画の API（ADR 0011）。YouTube へのアップは api/youtube.py（ADR 0012）。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.llm import catalog
from app.models import DayPlan, Session, VideoRow
from app.services import ai_queue, script_edits, video_preview, videos, voicevox
from app.video.script import MAX_CHARS, MAX_INSTRUCTION

router = APIRouter(prefix="/api")


class VoicevoxAction(BaseModel):
    action: Literal["start", "stop"]


class NewVideo(BaseModel):
    provider: Literal["claude", "chatgpt", "gemini"] = "claude"
    model: str | None = None  # 台本を書くモデル。None ならそのAIの既定
    instruction: str = Field("", max_length=MAX_INSTRUCTION)  # 話し方などの希望
    results: bool = False  # 予想と結果の動画にする（結果が出ているときだけ）
    # 答え合わせと、プロンプトの反省も入れる。day はその日の反省、all は全期間の反省（ADR 0017）
    reflection: Literal["day", "all"] | None = None
    hold: bool = False  # 台本ができたら止める。確かめてから動画を作る（ADR 0024）


@router.get("/plans/{plan_id}/videos")
def listing(plan_id: int):
    with Session() as session:
        return videos.listing(session, plan_id)


@router.get("/plans/{plan_id}/reflections")
def reflections(plan_id: int):
    """動画に入れられる、プロンプトの反省。動画で話せない文は除いてある。"""
    with Session() as session:
        plan = session.get(DayPlan, plan_id)
        if not plan:
            raise HTTPException(404, "見つかりません")
        return videos.reflections(session, plan)


@router.post("/plans/{plan_id}/videos")
def create(plan_id: int, body: NewVideo):
    try:
        model = catalog.check(body.provider, body.model)
    except catalog.UnknownModel as error:
        raise HTTPException(422, str(error)) from error
    why = ai_queue.problem(body.provider)
    if why:
        raise HTTPException(409, why)
    with Session.begin() as session:
        plan = session.get(DayPlan, plan_id, with_for_update=True)
        if not plan:
            raise HTTPException(404, "見つかりません")
        try:
            video = videos.start(
                session, plan, body.provider, body.results, model, body.instruction, body.reflection, body.hold
            )
            return {"id": video.id}
        except videos.NotReady as error:
            raise HTTPException(409, str(error)) from error


@router.get("/videos/{video_id}")
def detail(video_id: int):
    with Session() as session:
        video = session.get(VideoRow, video_id)
        if not video:
            raise HTTPException(404, "見つかりません")
        return videos.detail(session, video)


@router.post("/videos/{video_id}/render")
def rerender(video_id: int):
    with Session.begin() as session:
        # 二重に押しても、仕事を2つ作らない
        video = session.get(VideoRow, video_id, with_for_update=True)
        if not video:
            raise HTTPException(404, "見つかりません")
        try:
            return {"job": videos.rerender(session, video).id}
        except videos.NotReady as error:
            raise HTTPException(409, str(error)) from error


class LineIn(BaseModel):
    speaker: str = Field(max_length=20)
    text: str = Field(max_length=500)


class SceneIn(BaseModel):
    id: str = Field(max_length=40)
    lines: list[LineIn] = Field(max_length=100)


class ScriptIn(BaseModel):
    title: str = Field(max_length=500)
    scenes: list[SceneIn] = Field(max_length=200)
    version: str = Field(max_length=64)  # 開いたときの台本の印。ほかの画面で変わっていたら断る
    render: bool = False  # 保存したら、動画も作り直す


@router.get("/videos/{video_id}/script")
def script(video_id: int):
    """台本を直す画面の中身（ADR 0022）。"""
    with Session() as session:
        video = session.get(VideoRow, video_id)
        if not video:
            raise HTTPException(404, "見つかりません")
        try:
            return script_edits.view(session, video)
        except videos.NotReady as error:
            raise HTTPException(409, str(error)) from error


@router.put("/videos/{video_id}/script")
def save_script(video_id: int, body: ScriptIn):
    with Session.begin() as session:
        video = session.get(VideoRow, video_id, with_for_update=True)
        if not video:
            raise HTTPException(404, "見つかりません")
        try:
            scenes = [scene.model_dump() for scene in body.scenes]
            script_edits.save(session, video, body.title, scenes, body.version)
            if body.render:
                videos.rerender(session, video)
            return script_edits.view(session, video)
        except script_edits.BadScript as error:
            raise HTTPException(422, str(error)) from error
        except videos.NotReady as error:
            raise HTTPException(409, str(error)) from error


class FrameIn(BaseModel):
    scene: str = Field(max_length=40)
    speaker: str = Field(max_length=20)
    text: str = Field(max_length=MAX_CHARS)


@router.post("/videos/{video_id}/frame")
def frame(video_id: int, body: FrameIn):
    """1つのセリフの画面（試し見）。保存していないセリフも描ける。"""
    with Session() as session:
        video = session.get(VideoRow, video_id)
        if not video:
            raise HTTPException(404, "見つかりません")
        try:
            image = video_preview.frame(session, video, body.scene, body.speaker, body.text)
        except videos.NotReady as error:
            raise HTTPException(409, str(error)) from error
    return Response(image, media_type="image/jpeg")


@router.get("/videos/{video_id}/file")
def download(video_id: int):
    with Session() as session:
        video = session.get(VideoRow, video_id)
    path = videos.file_of(video) if video else None
    if not path:
        raise HTTPException(404, "動画のファイルがありません")
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.get("/voicevox")
def voicevox_status():
    return voicevox.status(ai_queue.bridge.alive)


@router.post("/voicevox")
def voicevox_action(body: VoicevoxAction):
    """VOICEVOX の起動・停止を頼む。動かすのは Mac 上の橋渡し（入れ物に Docker を操らせない）。"""
    if not ai_queue.bridge.alive:
        raise HTTPException(409, "AIの橋渡しが動いていません。ターミナルで ./start.sh を実行してください")
    try:
        voicevox.ask(body.action)
    except voicevox.Busy as error:
        raise HTTPException(409, str(error)) from error
    return voicevox.status(True)
