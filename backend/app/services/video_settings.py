"""動画の設定のうち、DBに置くもの：言葉の読み方とレイアウト（ADR 0021）、声と BGM の調整（ADR 0023）。"""

import itertools

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import VideoLayout, VideoReading, VideoRow, VideoSound
from app.video import reading, sound
from app.video.layout import STANDARD, BadLayout, read
from app.video.script import as_lines

STANDARD_NAME = "標準"
MAX_READINGS, MAX_LAYOUTS, MAX_NAME = 1000, 50, 30
CANDIDATE_VIDEOS = 10  # 読み方の候補を拾う台本の数（新しい動画から）


class Conflict(Exception):
    """画面にそのまま出せる、保存できない理由。"""


# ---- 読み方


def readings(session: Session) -> list[dict]:
    rows = session.scalars(select(VideoReading).order_by(VideoReading.word))
    return [{"id": r.id, "word": r.word, "reading": r.reading, "accent": r.accent} for r in rows]


def readings_map(session: Session) -> dict[str, str]:
    return {r["word"]: r["reading"] for r in readings(session)}


def accents_map(session: Session) -> dict[str, int]:
    """読み方 → 声が下がる所。VOICEVOX に任せるものは入れない。"""
    return {r["reading"]: r["accent"] for r in readings(session) if r["accent"] is not None}


def save_reading(
    session: Session, word: str, kana: str, row: VideoReading | None = None, accent: int | None = None
) -> VideoReading:
    word, kana = reading.clean(word, kana)
    accent = reading.check_accent(kana, accent)
    same = session.scalar(select(VideoReading).where(VideoReading.word == word))
    if same and same is not row:
        raise Conflict(f"「{word}」は、もう登録してあります（{same.reading}）。一覧から直してください")
    # VOICEVOX の辞書の見出しは読み方なので、同じ読み方には1つのアクセントしか付けられない
    for other in session.scalars(select(VideoReading).where(VideoReading.reading == kana)):
        if accent is not None and other is not row and other.accent not in (None, accent):
            raise Conflict(f"同じ読み方の「{other.word}」と、アクセントをそろえてください")
    if row is None:
        if len(readings(session)) >= MAX_READINGS:
            raise Conflict(f"読み方は{MAX_READINGS}件まで登録できます")
        row = VideoReading(word=word, reading=kana)
        session.add(row)
    row.word, row.reading, row.accent = word, kana, accent
    session.flush()
    return row


def reading_candidates(session: Session) -> dict:
    """新しい動画の台本から、読み方を登録していない言葉を拾う。AIは使わない。"""
    # 台本が届いていない行は JSON の null のこともあるので、SQL では見分けない
    scripts = (s for s in session.scalars(select(VideoRow.script).order_by(VideoRow.id.desc())) if s)
    recent = list(itertools.islice(scripts, CANDIDATE_VIDEOS))
    lines = [text for s in recent for scene in s["scenes"].values() for _, text in as_lines(scene)]
    return {"videos": len(recent), "words": reading.candidates(lines, readings_map(session))}


# ---- レイアウト


def layouts(session: Session) -> list[dict]:
    """「標準」（消せない・変えられない。id は None）と、作ったもの。"""
    rows = list(session.scalars(select(VideoLayout).order_by(VideoLayout.id)))
    made = [{"id": r.id, "name": r.name, "settings": r.settings, "active": r.active} for r in rows]
    standard = {
        "id": None,
        "name": STANDARD_NAME,
        "settings": STANDARD.model_dump(),
        "active": not any(r.active for r in rows),
    }
    return [standard, *made]


def active_layout(session: Session) -> dict:
    found = next(x for x in layouts(session) if x["active"])
    return {"name": found["name"], "settings": found["settings"]}


def save_layout(session: Session, name: str, settings: dict, row: VideoLayout | None = None) -> VideoLayout:
    name = name.strip()
    if not name or len(name) > MAX_NAME:
        raise BadLayout(f"名前は、1〜{MAX_NAME}文字で入れてください")
    checked = read(settings).model_dump()
    same = session.scalar(select(VideoLayout).where(VideoLayout.name == name))
    if name == STANDARD_NAME or (same and same is not row):
        raise Conflict(f"「{name}」は、もう使っています。別の名前にしてください")
    if row is None:
        if len(layouts(session)) > MAX_LAYOUTS:
            raise Conflict(f"レイアウトは{MAX_LAYOUTS}個まで作れます")
        row = VideoLayout(name=name, settings=checked)
        session.add(row)
    row.name, row.settings = name, checked
    session.flush()
    return row


def use_layout(session: Session, row: VideoLayout | None) -> None:
    """これから作る動画に使うレイアウトを選ぶ。None なら「標準」。"""
    session.execute(update(VideoLayout).values(active=False))
    if row:
        session.execute(update(VideoLayout).where(VideoLayout.id == row.id).values(active=True))


# ---- 声と BGM


def current_sound(session: Session) -> sound.Sound:
    """これから作る動画と、試し聞きに使う値。まだ決めていなければ「標準」。"""
    row = session.get(VideoSound, 1)
    return sound.read(row.settings) if row else sound.STANDARD


def save_sound(session: Session, settings: dict) -> None:
    checked = sound.read(settings).model_dump()
    session.merge(VideoSound(id=1, settings=checked))


def reset_sound(session: Session) -> None:
    if row := session.get(VideoSound, 1):
        session.delete(row)
