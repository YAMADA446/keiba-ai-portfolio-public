"""動画の設定の API：言葉の読み方、素材の取り込み、レイアウト（ADR 0021）、声と BGM の調整（ADR 0023）。"""

import io
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.models import Session, VideoLayout, VideoReading
from app.services import video_assets, video_settings
from app.services.videos import asset_dir, upload_dir
from app.video import bgm, character, reading, render, sound
from app.video.cards import PARTNER, SPEAKER, Card
from app.video.layout import BadLayout, read
from app.video.script import MAX_CHARS

router = APIRouter(prefix="/api")
Who = Literal["zundamon", "metan"]  # URL に使う名前
NAMES = {"zundamon": SPEAKER, "metan": PARTNER}
Kind = Literal["normal", "win", "lose"]
File = Annotated[bytes, Body(media_type="application/octet-stream")]
Credit = Annotated[str, Query(max_length=bgm.MAX_CREDIT_CHARS)]


def _found(session, model, row_id: int):
    row = session.get(model, row_id, with_for_update=True)
    if not row:
        raise HTTPException(404, "見つかりません")
    return row


# ---- 読み方


class ReadingIn(BaseModel):
    word: str = Field(max_length=200)
    reading: str = Field(max_length=200)
    accent: int | None = Field(None, ge=0)  # 声が下がる所。None は VOICEVOX に任せる


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    speaker: Who = "zundamon"
    draft: ReadingIn | None = None  # まだ登録していない読み方。この1回だけ使う


@router.get("/video-readings")
def readings():
    with Session() as session:
        return video_settings.readings(session)


def _save_reading(body: ReadingIn, row_id: int | None = None) -> dict:
    with Session.begin() as session:
        row = _found(session, VideoReading, row_id) if row_id is not None else None
        try:
            row = video_settings.save_reading(session, body.word, body.reading, row, body.accent)
        except reading.BadReading as error:
            raise HTTPException(422, str(error)) from error
        except video_settings.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"id": row.id, "word": row.word, "reading": row.reading, "accent": row.accent}


@router.post("/video-readings")
def add_reading(body: ReadingIn):
    return _save_reading(body)


class Words(BaseModel):
    words: list[Annotated[str, Field(min_length=1, max_length=reading.MAX_WORD)]] = Field(min_length=1, max_length=20)


@router.get("/video-readings/candidates")
def reading_candidates():
    """台本に出てくる、まだ読み方を登録していない言葉。"""
    with Session() as session:
        return video_settings.reading_candidates(session)


def _need_voicevox(error: render.RenderError) -> HTTPException:
    return HTTPException(409, f"読み上げられません。「動画」の画面で VOICEVOX を起動してください（{error}）")


@router.post("/video-readings/guess")
def guess(body: Words):
    """VOICEVOX の今の読み。言葉だけで調べるので、文の中での読みとは違うことがある。"""
    try:
        return render.guess(body.words)
    except render.RenderError as error:
        raise _need_voicevox(error) from error


def _placed_voices() -> dict[str, dict]:
    """立ち絵の character.json の声。話し手の名前 → voice。"""
    return {n: character.voice_of(render.folder_of(asset_dir(), upload_dir(), n)) for n in NAMES.values()}


@router.post("/video-readings/speak")
def speak(body: Speech):
    """登録した読み方で読み上げる（試し聞き）。動画と同じ声と話し方を使う。"""
    with Session() as session:
        known, chosen = video_settings.readings_map(session), video_settings.current_sound(session)
        accents = video_settings.accents_map(session)
    if body.draft:
        try:
            word, kana = reading.clean(body.draft.word, body.draft.reading)
            accent = reading.check_accent(kana, body.draft.accent)
        except reading.BadReading as error:
            raise HTTPException(422, str(error)) from error
        known[word] = kana
        accents.pop(kana, None)
        if accent is not None:
            accents[kana] = accent
    name = NAMES[body.speaker]
    try:
        wav = render.speak(body.text, name, chosen.style(name, _placed_voices()[name]), known, accents)
    except render.RenderError as error:
        raise _need_voicevox(error) from error
    return Response(wav, media_type="audio/wav")


@router.put("/video-readings/{row_id}")
def change_reading(row_id: int, body: ReadingIn):
    return _save_reading(body, row_id)


@router.delete("/video-readings/{row_id}")
def remove_reading(row_id: int):
    with Session.begin() as session:
        session.delete(_found(session, VideoReading, row_id))
        return {"ok": True}


# ---- 素材


class CreditIn(BaseModel):
    text: str = Field(max_length=3000)


def _change(action: Callable[[], None]) -> dict:
    """素材を変え、新しい一覧を返す。"""
    with Session() as session:
        try:
            video_assets.check_idle(session)
            action()
        except video_assets.InUse as error:
            raise HTTPException(409, str(error)) from error
        except video_assets.BadAsset as error:
            raise HTTPException(422, str(error)) from error
    return video_assets.listing()


def _sized(data: bytes) -> bytes:
    if len(data) > video_assets.MAX_BYTES:
        raise HTTPException(413, f"ファイルが大きすぎます（{video_assets.MAX_BYTES // 1024 // 1024}MB まで）")
    return data


def _file(path: Path | None) -> FileResponse:
    if not path:
        raise HTTPException(404, "素材がありません")
    return FileResponse(path)


@router.get("/video-assets")
def assets():
    return video_assets.listing()


@router.get("/video-assets/characters/{who}")
def character_image(who: Who):
    return _file(video_assets.character_image(NAMES[who]))


@router.put("/video-assets/characters/{who}")
def save_character(who: Who, data: File, credit: Credit = ""):
    return _change(lambda: video_assets.save_character(NAMES[who], _sized(data), credit))


@router.delete("/video-assets/characters/{who}")
def remove_character(who: Who):
    return _change(lambda: video_assets.remove(NAMES[who]))


@router.get("/video-assets/bgm/{kind}")
def bgm_file(kind: Kind):
    return _file(bgm.find(asset_dir(), upload_dir()).get(kind))


@router.put("/video-assets/bgm/{kind}")
def save_bgm(kind: Kind, data: File):
    return _change(lambda: video_assets.save_bgm(kind, _sized(data)))


@router.delete("/video-assets/bgm/{kind}")
def remove_bgm(kind: Kind):
    return _change(lambda: video_assets.remove_bgm(kind))


@router.put("/video-assets/bgm-credit")
def save_bgm_credit(body: CreditIn):
    return _change(lambda: video_assets.save_credit(bgm.FOLDER, body.text))


@router.get("/video-assets/background")
def background_file():
    return _file(video_assets.background_file())


@router.put("/video-assets/background")
def save_background(data: File, credit: Credit = ""):
    return _change(lambda: video_assets.save_background(_sized(data), credit))


@router.delete("/video-assets/background")
def remove_background():
    return _change(lambda: video_assets.remove(render.BACKGROUND_FOLDER))


# ---- レイアウト


class LayoutIn(BaseModel):
    name: str = Field(max_length=200)
    settings: dict


class LayoutChoice(BaseModel):
    id: int | None  # None は「標準」


# 見本の場面。レース名・馬名・数字は架空（記録を使わない）
SAMPLE = Card(
    "race1",
    "見本11R 架空ステークス",
    [
        "◎ 3 カクウボシ",
        "○ 5 ユメノミチ",
        "▲ 8 ミホンノカゼ",
        "買い目：3連単 フォーメーション 1着 3 ／ 2着 5,8 ／ 3着 1,2,5,8（6点）",
        "6点 600円",
    ],
)
SAMPLE_LINE = "これは見本の字幕なのだ。長いセリフは、このように2行になるのだ。表には重ならないのだ"


@router.get("/video-layouts")
def layouts():
    with Session() as session:
        return video_settings.layouts(session)


def _save_layout(body: LayoutIn, row_id: int | None = None) -> dict:
    with Session.begin() as session:
        row = _found(session, VideoLayout, row_id) if row_id is not None else None
        try:
            return {"id": video_settings.save_layout(session, body.name, body.settings, row).id}
        except BadLayout as error:
            raise HTTPException(422, str(error)) from error
        except video_settings.Conflict as error:
            raise HTTPException(409, str(error)) from error


@router.post("/video-layouts")
def add_layout(body: LayoutIn):
    return _save_layout(body)


@router.post("/video-layouts/use")
def use_layout(body: LayoutChoice):
    with Session.begin() as session:
        row = None if body.id is None else _found(session, VideoLayout, body.id)
        video_settings.use_layout(session, row)
        return {"ok": True}


@router.post("/video-layouts/preview")
def preview(settings: dict):
    """今の素材で描いた、見本の1枚。保存はしない。"""
    try:
        layout = read(settings)
    except BadLayout as error:
        raise HTTPException(422, str(error)) from error
    zundamon, metan = (
        character.load_still(render.folder_of(asset_dir(), upload_dir(), name)) for name in (SPEAKER, PARTNER)
    )
    picture = render.load_background(upload_dir())
    image = render.slide(SAMPLE, SAMPLE_LINE, zundamon, SPEAKER, metan, layout, picture)
    out = io.BytesIO()
    image.resize((960, 540)).save(out, "JPEG", quality=85)
    return Response(out.getvalue(), media_type="image/jpeg")


@router.put("/video-layouts/{row_id}")
def change_layout(row_id: int, body: LayoutIn):
    return _save_layout(body, row_id)


@router.delete("/video-layouts/{row_id}")
def remove_layout(row_id: int):
    """使っているものを消したら、「標準」に戻る。"""
    with Session.begin() as session:
        session.delete(_found(session, VideoLayout, row_id))
        return {"ok": True}


# ---- 声と BGM


class SoundSample(BaseModel):
    settings: dict
    bgm: Kind = "normal"


# 見本の掛け合い。馬名は架空（記録を使わない）
SAMPLE_TALK = [
    (SPEAKER, "本命は3番、カクウボシなのだ！"),
    (PARTNER, "当たるとは限らないわ。落ち着きなさい。"),
    (SPEAKER, "わかったのだ。"),
]


def _read_sound(settings: dict) -> sound.Sound:
    try:
        return sound.read(settings)
    except sound.BadSound as error:
        raise HTTPException(422, str(error)) from error


@router.get("/video-sound")
def sound_settings():
    """今の値と「標準」の値。saved は、画面で決めた値があるか。"""
    placed = _placed_voices()
    with Session() as session:
        chosen = video_settings.current_sound(session)
    return {
        "settings": sound.filled(chosen, placed),
        "standard": sound.filled(sound.STANDARD, placed),
        "saved": chosen != sound.STANDARD,
    }


@router.put("/video-sound")
def save_sound(settings: dict):
    _read_sound(settings)
    with Session.begin() as session:
        video_settings.save_sound(session, settings)
    return {"ok": True}


@router.delete("/video-sound")
def reset_sound():
    with Session.begin() as session:
        video_settings.reset_sound(session)
    return {"ok": True}


@router.post("/video-sound/preview")
def sound_sample(body: SoundSample):
    """まだ保存していない値で、見本の掛け合いを聞く。BGM があれば重ねる。"""
    chosen, placed = _read_sound(body.settings), _placed_voices()
    with Session() as session:
        known, accents = video_settings.readings_map(session), video_settings.accents_map(session)
    music = bgm.find(asset_dir(), upload_dir()).get(body.bgm)
    try:
        wav = render.sample(
            SAMPLE_TALK,
            lambda text, name: render.speak(text, name, chosen.style(name, placed[name]), known, accents),
            chosen,
            music,
        )
    except render.VoicevoxError as error:
        raise _need_voicevox(error) from error
    except render.RenderError as error:
        raise HTTPException(409, str(error)) from error
    return Response(wav, media_type="audio/wav")
