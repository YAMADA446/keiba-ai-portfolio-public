"""動画の素材を、画面から取り込む（ADR 0021）。立ち絵・BGM・背景の画像。

置く場所は ASSET_UPLOAD_DIR だけ。利用者がフォルダ（ASSET_DIR）に置いた素材は、読むだけで、書き換えも消しもしない。
取り込んだものを先に使い、外すとフォルダの素材に戻る。受け取った名前はファイル名に使わない。
"""

import io
import json
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job
from app.services.videos import asset_dir, upload_dir
from app.status import ACTIVE
from app.video import bgm, character, render
from app.video.cards import BGM_OF_MOOD, CAST
from app.video.layout import H, W

MAX_BYTES = 40 * 1024 * 1024  # 受け取る上限。nginx の client_max_body_size と合わせる
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 25_000_000  # 開くとメモリを使い切る画像を断る
MAX_HEIGHT = 1500  # 立ち絵の高さ（画面では1000ピクセルまで）
MAX_ENTRIES = 200  # ZIP の中のファイルの数
FORMATS = ("JPEG", "PNG", "WEBP")
MOODS = ("normal", *BGM_OF_MOOD)  # 場面が使う表情（cards.Card.mood）
NORMAL = character.NORMAL_FILE  # 差分に必ず要る絵
CREDIT_FILE = character.CREDIT_FILE
POSES = {  # ファイル名 → 表情
    f"{mood}_{eyes}_{mouth}.png": mood for mood in MOODS for eyes in character.EYES for mouth in character.MOUTHS
}
SOUNDS = {".mp3": "mp3", ".m4a": "mov", ".wav": "wav", ".ogg": "ogg"}  # 拡張子 → ffmpeg の読み方


class BadAsset(Exception):
    """画面にそのまま出せる、使えない理由。"""


class InUse(Exception):
    """動画を作っている間は、素材を変えない（途中で絵や曲が変わらないように）。"""


def check_idle(session: Session) -> None:
    if session.scalar(select(Job.id).where(Job.kind == "video", Job.status.in_(ACTIVE)).limit(1)):
        raise InUse("動画を作っています。終わってから素材を変えてください")


# ---- 置き場所


def _folder(group: str) -> Path:
    """group は 話し手の名前・BGM・背景。"""
    return upload_dir() / (CAST[group].folder if group in CAST else group)


def _write(path: Path, data: bytes) -> None:
    """書きかけのファイルを見せない。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    part.write_bytes(data)
    part.replace(path)


def save_credit(group: str, text: str) -> None:
    """作者の表記。BGM だけは、1行に1つずつ何行でも書ける。"""
    lines = [" ".join(line.split())[: bgm.MAX_CREDIT_CHARS] for line in text.splitlines() if line.strip()]
    limit = bgm.MAX_CREDITS if group == bgm.FOLDER else 1
    _write(_folder(group) / CREDIT_FILE, "\n".join(lines[:limit]).encode())


def remove(group: str) -> None:
    """取り込んだ立ち絵か背景を外す。フォルダに置いた素材は消さない。"""
    shutil.rmtree(_folder(group), ignore_errors=True)


# ---- 画像


def _open(data: bytes) -> Image.Image:
    if len(data) > MAX_IMAGE_BYTES:
        raise BadAsset(f"画像が大きすぎます（1枚 {MAX_IMAGE_BYTES // 1024 // 1024}MB まで）")
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise BadAsset("画像の縦横が大きすぎます")
            return ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise BadAsset("画像を読めません（PNG・WebP・JPEG が使えます）") from error


def _pose(data: bytes) -> Image.Image:
    """立ち絵の1枚。大きい絵は、読んだらすぐ縮める（差分をまとめて持つので、メモリを使い切らないように）。"""
    image = _open(data)
    if image.height <= MAX_HEIGHT:
        return image
    return image.resize((max(1, round(image.width * MAX_HEIGHT / image.height)), MAX_HEIGHT), Image.Resampling.LANCZOS)


def _png(image: Image.Image) -> bytes:
    """付いた情報（位置など）を残さずに書き直す。"""
    plain = Image.new("RGBA", image.size)
    plain.paste(image)
    out = io.BytesIO()
    plain.save(out, "PNG")
    return out.getvalue()


def _unzip(data: bytes) -> tuple[dict[str, Image.Image], str]:
    """差分の絵と、作者の表記。決まった名前だけを読み、フォルダの名前は使わない。"""
    images: dict[str, Image.Image] = {}
    texts: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise BadAsset(f"ZIP の中のファイルが多すぎます（{MAX_ENTRIES}個まで）")
            for entry in entries:
                *folders, name = entry.filename.split("/")
                if "__MACOSX" in folders or name not in (*POSES, CREDIT_FILE, character.MANIFEST):
                    continue
                if name in images or name in texts:
                    raise BadAsset(f"ZIP の中に {name} が2つあります")
                limit = MAX_IMAGE_BYTES if name in POSES else 100_000
                with archive.open(entry) as file:
                    body = file.read(limit + 1)  # 書いてある大きさは信じず、読む量で止める
                if len(body) > limit:
                    raise BadAsset(f"ZIP の中の {name} が大きすぎます")
                if name not in POSES:
                    texts[name] = body
                    continue
                images[name] = _pose(body)
                if sum(x.width * x.height for x in images.values()) > 2 * MAX_PIXELS:
                    raise BadAsset("ZIP の中の絵が、合わせて大きすぎます（横に長すぎないか確かめてください）")
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError, OSError) as error:
        raise BadAsset("ZIP を読めません（パスワードのない、ふつうの ZIP が使えます）") from error
    return images, _zip_credit(texts)


def _zip_credit(texts: dict[str, bytes]) -> str:
    written = texts.get(CREDIT_FILE, b"").decode("utf-8", "replace").strip()
    if written:
        return written
    try:
        info = json.loads(texts.get(character.MANIFEST, b"{}"))
    except ValueError:
        return ""
    credit = info.get("credit", "") if isinstance(info, dict) else ""
    return credit if isinstance(credit, str) else ""


# ---- 立ち絵


def save_character(name: str, data: bytes, credit: str = "") -> None:
    """1枚絵か、差分の ZIP を取り込む。前に取り込んだものと入れ替える。声は変えない。"""
    if zipfile.is_zipfile(io.BytesIO(data)):
        images, found_credit = _unzip(data)
        if not images:
            raise BadAsset(f"ZIP の中に差分の絵がありません（{NORMAL} のような名前にしてください）")
        if NORMAL not in images:
            raise BadAsset(f"ZIP の中に {NORMAL}（ふつうの表情・目を開く・口を閉じる）が必要です")
        if len({image.size for image in images.values()}) > 1:
            raise BadAsset("差分の絵の大きさがそろっていません（動かすと、ずれて見えます）")
    else:
        images, found_credit = {NORMAL: _pose(data)}, ""
    info = {
        "name": name,
        "moods": [mood for mood in MOODS if any(POSES[file] == mood for file in images)],
        # 声のクレジットは話し手ごとに決まっているので、ZIP の中の声の設定は使わない
        "voice": character.voice_of(render.cast_folder(asset_dir(), name)),
    }
    folder = _folder(name)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".part-") as work:  # そろってから入れ替える
        new = Path(work) / "new"
        new.mkdir()
        for file, image in images.items():
            (new / file).write_bytes(_png(image))
        (new / character.MANIFEST).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        old = Path(work) / "old"
        if folder.exists():
            folder.rename(old)
        try:
            new.rename(folder)
        except OSError:  # 前のものを失わない
            if old.exists():
                old.rename(folder)
            raise
    save_credit(name, credit.strip() or found_credit)


def character_image(name: str) -> Path | None:
    """画面に出す、ふつうの表情の絵。"""
    return character.still_of(render.folder_of(asset_dir(), upload_dir(), name))


# ---- BGM


def _sound(data: bytes) -> str:
    """中身から拡張子を決める。送られた名前は信じない（曲のふりをした再生リストなどを断る）。"""
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0 and data[1] & 0x06):
        return ".mp3"
    if data[4:8] == b"ftyp":
        return ".m4a"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return ".wav"
    if data[:4] == b"OggS":
        return ".ogg"
    raise BadAsset("曲を読めません（mp3・m4a・wav・ogg が使えます）")


def save_bgm(kind: str, data: bytes) -> None:
    ext = _sound(data)
    folder = _folder(bgm.FOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".part-") as work:
        source = Path(work) / f"music{ext}"
        source.write_bytes(data)
        try:
            render.run_ffmpeg(bgm.check_command(source, SOUNDS[ext]), timeout=60)
        except render.RenderError as error:
            raise BadAsset(
                "曲を読めません（壊れているか、音が入っていません）。別のファイルを選んでください"
            ) from error
        source.replace(folder / f"{kind}{ext}")  # 新しい曲を置いてから、形の違う前の曲を消す
    _remove_songs(kind, keep=ext)


def _remove_songs(kind: str, keep: str = "") -> None:
    for ext in bgm.EXTENSIONS:
        if ext != keep:
            (_folder(bgm.FOLDER) / f"{kind}{ext}").unlink(missing_ok=True)


def remove_bgm(kind: str) -> None:
    _remove_songs(kind)


# ---- 背景


def save_background(data: bytes, credit: str = "") -> None:
    """画面いっぱいになるよう、はみ出す所を切り取る。"""
    image = _open(data)
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    out = io.BytesIO()
    ImageOps.fit(flat, (W, H), Image.Resampling.LANCZOS).save(out, "JPEG", quality=92)
    _write(_folder(render.BACKGROUND_FOLDER) / render.BACKGROUND_FILE, out.getvalue())
    save_credit(render.BACKGROUND_FOLDER, credit)


def background_file() -> Path | None:
    path = _folder(render.BACKGROUND_FOLDER) / render.BACKGROUND_FILE
    return path if path.is_file() else None


# ---- 一覧


def _state(path: Path | None) -> dict:
    """どこの素材か。version は、中身が変わると変わる印（画面が古い絵や曲を出さないため）。"""
    if not path:
        return {"source": "なし", "version": ""}
    source = "取り込み" if path.is_relative_to(upload_dir()) else "フォルダ"
    return {"source": source, "version": str(path.stat().st_mtime_ns)}


def listing() -> dict:
    """今、動画に使う素材。"""
    characters = []
    for name in CAST:
        folder = render.folder_of(asset_dir(), upload_dir(), name)
        poses = sum((folder / file).is_file() for file in POSES)
        characters.append(
            dict(
                name=name,
                **_state(character_image(name)),
                poses=poses,
                all_poses=len(POSES),
                credit=render.credit_of(folder),
            )
        )
    songs = bgm.find(asset_dir(), upload_dir())
    mine = _folder(bgm.FOLDER) / CREDIT_FILE
    return dict(
        characters=characters,
        bgm=[dict(kind=kind, **_state(songs.get(kind))) for kind in bgm.KINDS],
        bgm_credit=mine.read_text(encoding="utf-8") if mine.is_file() else "",  # 画面で書いた表記
        bgm_credits=bgm.credits(asset_dir(), upload_dir()),  # 説明欄に載る表記
        background=dict(**_state(background_file()), credit=render.background_credit(upload_dir())),
    )
