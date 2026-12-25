"""動画を作る前の試し見（ADR 0024）。動画と同じプログラムで、1つのセリフの画面を描く。何も保存しない。"""

import io

from sqlalchemy.orm import Session

from app.models import VideoRow
from app.services import script_edits, video_settings
from app.services.videos import NotReady, asset_dir, upload_dir
from app.video import character, render
from app.video.cards import CAST, PARTNER, SPEAKER
from app.video.layout import read
from app.video.script import as_lines

SIZE = (960, 540)


def frame(session: Session, video: VideoRow, scene: str, speaker: str, text: str) -> bytes:
    """保存していないセリフも描ける（JPEG）。立ち絵は、目を開けて口を閉じた絵。"""
    card = next((c for c in script_edits.cards_of(session, video) if c.id == scene), None)
    if not card:
        raise NotReady("場面が見つかりません。画面を読み直してください")
    if speaker not in CAST:
        raise NotReady("話し手が見つかりません")
    said, now = as_lines(video.script["scenes"][scene]), (speaker, " ".join(text.split()))
    # 買い目の画面は、セリフの順番で切り替わる。保存していないセリフは順番が分からないので、はじめの画面で描く
    card = card.page(said.index(now) if now in said else 0, len(said))
    layout = read(video_settings.active_layout(session)["settings"])
    poses = {name: character.load_still(render.folder_of(asset_dir(), upload_dir(), name), card.mood) for name in CAST}
    image = render.slide(
        card,
        " ".join(text.split()),
        poses[speaker],
        speaker,
        poses[PARTNER if speaker == SPEAKER else SPEAKER],
        layout,
        render.load_background(upload_dir()),
    )
    out = io.BytesIO()
    image.resize(SIZE).save(out, "JPEG", quality=85)
    return out.getvalue()
