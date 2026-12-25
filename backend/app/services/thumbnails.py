"""解説動画のサムネイル（ADR 0015）。利用者が選んだ画像を、YouTube に合う形にして動画と同じフォルダに置く。

YouTube へ送るのは、動画を上げるとき（services/youtube.py）だけ。選んだだけでは送らない。
"""

import io
from pathlib import Path

from PIL import Image, ImageOps

from app.models import VideoRow
from app.services.videos import video_dir

SIZE = (1280, 720)  # YouTube のすすめる大きさ
MIN_WIDTH = 640  # YouTube の下限
YOUTUBE_MAX_BYTES = 2 * 1024 * 1024
MAX_BYTES = 4 * 1024 * 1024  # 受け取る上限。nginx の client_max_body_size と合わせる
MAX_PIXELS = 40_000_000  # 開くとメモリを使い切る画像を断る
FORMATS = ("JPEG", "PNG", "WEBP")


class BadImage(Exception):
    """画面にそのまま出せる、使えない理由。"""


def _path(video: VideoRow) -> Path:
    return video_dir() / f"{video.id}.thumbnail.jpg"


def convert(data: bytes) -> bytes:
    """1280×720 の JPEG にする。切り取らず、足りない所は黒で埋める。位置情報などの付いた情報は残さない。"""
    if len(data) > MAX_BYTES:
        raise BadImage(f"画像が大きすぎます（{MAX_BYTES // 1024 // 1024}MB まで）")
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise BadImage("画像の縦横が大きすぎます")
            upright = ImageOps.exif_transpose(image)
            if upright.width < MIN_WIDTH:
                raise BadImage(f"画像が小さすぎます（横 {MIN_WIDTH} ピクセル以上。1280×720 をすすめます）")
            rgba = upright.convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise BadImage("画像を読めません（JPEG・PNG・WebP が使えます）") from error
    flat = Image.new("RGB", rgba.size)  # 透明な所は黒
    flat.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    ImageOps.pad(flat, SIZE).save(out, "JPEG", quality=90)
    if out.tell() > YOUTUBE_MAX_BYTES:
        raise BadImage("画像が大きすぎます（YouTube の上限は 2MB）")
    return out.getvalue()


def save(video: VideoRow, data: bytes) -> None:
    path = _path(video)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")  # 書きかけの画像を見せない
    part.write_bytes(convert(data))
    part.replace(path)


def remove(video: VideoRow) -> None:
    _path(video).unlink(missing_ok=True)


def file_of(video: VideoRow) -> Path | None:
    path = _path(video)
    return path if path.exists() else None


def version(video: VideoRow) -> str:
    """画像が変わると変わる印（画面が古い画像を出さないため）。なければ空。"""
    path = file_of(video)
    return str(path.stat().st_mtime_ns) if path else ""
