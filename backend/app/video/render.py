"""台本から動画を組み立てる。音声は VOICEVOX（手元のDocker）、画面は Pillow、つなぐのは ffmpeg。

外へは何も送らない。作るのは、YouTube にそのままアップできる MP4（横1920×1080）と、説明文。
"""

import io
import itertools
import os
import subprocess
import tempfile
import unicodedata
import wave
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

from app.video import bgm, character, dictionary, reading
from app.video.cards import CAST, CREDIT, NOTICE, PARTNER, SPEAKER, Card, japanese_date
from app.video.character import Character
from app.video.layout import DARK, SIDE, STANDARD, H, Layout, W, rgb
from app.video.layout import LIGHT as WHITE
from app.video.script import as_lines
from app.video.sound import STANDARD as STANDARD_SOUND
from app.video.sound import Sound

FPS = 30
GAP = STANDARD_SOUND.gap  # セリフの後の間（秒）。画面で変えられる（ADR 0023）
ZUNDAMON = 3  # VOICEVOX の話者（ずんだもん・ノーマル）
CHARACTER_HEIGHT = 1000  # 立ち絵の高さ（画面の下ではみ出し、ひざから上が見える）
CHARACTER_TOP = 150
TABLE_TOP = 170
TABLE_MIN = 26  # 表の文字は、入りきらないときここまで小さくする
# 標準のレイアウトの値（表は2人の間、画面のまん中に置く。ADR 0020）
TABLE_SIZE, TABLE_WIDTH, TABLE_LEFT = STANDARD.table_size, STANDARD.table_width, STANDARD.table_left
TABLE_HEIGHT, SUBTITLE_SIZE = STANDARD.table_height, STANDARD.subtitle_size
HALF = 0.6  # 半角の文字の幅（全角を1とする。Noto CJK の数字は約0.56）
SUBTITLE_MIN = 36  # 字幕の文字は、2行に入らない長いセリフではここまで小さくする
SUBTITLE_WIDTH = 1700
SUBTITLE_ROWS = 2  # 3行にすると、いっぱいの表に重なる
FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
)


class RenderError(RuntimeError):
    """画面にそのまま出せる説明。"""


class VoicevoxError(RenderError):
    """VOICEVOX と話せない。"""


# ---- 音声


def voicevox_url() -> str:
    return os.getenv("VOICEVOX_URL", "http://voicevox:50021")


VOICE_KEYS = ("speedScale", "pitchScale", "intonationScale", "volumeScale")  # 立ち絵の設定で変えてよい話し方


@contextmanager
def _voicevox_errors() -> Iterator[None]:
    """VOICEVOX との通信の失敗を、画面に出せる説明にする。"""
    try:
        yield
    except httpx.ConnectError as error:
        raise VoicevoxError(
            "VOICEVOX が動いていません。docker compose --profile video up -d voicevox を実行してください"
        ) from error
    except httpx.HTTPError as error:
        raise VoicevoxError(f"VOICEVOX で読み上げられませんでした：{error}") from error


def _query(client: httpx.Client, text: str, speaker: int) -> dict:
    """読みとアクセントを決めてもらう（まだ声にはしない）。"""
    reply = client.post("/audio_query", params={"text": text, "speaker": speaker})
    reply.raise_for_status()
    return reply.json()


def guess(words: list[str], client: httpx.Client | None = None) -> dict[str, str]:
    """VOICEVOX が今どう読むかを、言葉ごとにカタカナで返す。"""
    with _voicevox_errors(), client or httpx.Client(base_url=voicevox_url(), timeout=10) as client:
        return {
            word: "".join(m["text"] for p in _query(client, word, ZUNDAMON)["accent_phrases"] for m in p["moras"])
            for word in words
        }


def use_dictionary(accents: dict[str, int]) -> None:
    """登録したアクセントを、VOICEVOX の辞書に写す。"""
    with _voicevox_errors(), httpx.Client(base_url=voicevox_url(), timeout=10) as client:
        dictionary.sync(client, accents)


def synthesize(
    text: str, speaker: int | str = ZUNDAMON, client: httpx.Client | None = None, style: dict | None = None
) -> bytes:
    """VOICEVOX で読み上げ、WAV を返す。style は話し方（速さ・抑揚など）。"""
    try:
        speaker = int(speaker)
        changes = {k: float(v) for k, v in (style or {}).items() if k in VOICE_KEYS}
    except (TypeError, ValueError) as error:
        raise RenderError(f"立ち絵の声の設定（character.json の voice）が数ではありません：{error}") from error
    client = client or httpx.Client(base_url=voicevox_url(), timeout=120)
    with _voicevox_errors():
        body = _query(client, text, speaker) | changes
        voice = client.post("/synthesis", params={"speaker": speaker}, json=body)
        voice.raise_for_status()
    return voice.content


def seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as f:
        return f.getnframes() / f.getframerate()


# ---- 画面


def font_path() -> str | None:
    for path in (os.getenv("VIDEO_FONT", ""), *FONT_CANDIDATES):
        if path and Path(path).exists():
            return path
    return None


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = font_path()
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


def _fits(text: str, width: int, half: float) -> int:
    """width に収まる文字数。半角の文字は half 文字分と数える。"""
    used = 0.0
    for i, char in enumerate(text):
        used += half if unicodedata.east_asian_width(char) in ("Na", "H", "N") else 1
        if used > width:
            return max(i, 1)
    return len(text)


def wrap(text: str, width: int, half: float = 1) -> list[str]:
    """日本語を、決まった文字数で折り返す。数字（3,5 や 1,200、21.7%）の途中では切らず、行の頭に「、」などを置かない。"""
    out = []
    for part in text.split("\n"):
        lines = []
        while (cut := _fits(part, width, half)) < len(part):
            while cut > 1 and _in_number(part, cut):
                cut -= 1
            lines.append(part[:cut])
            part = part[cut:]
        out += [*lines, part]
    return out


def _in_number(text: str, i: int) -> bool:
    """text[:i] と text[i:] の境目が、数字の途中か。区切りのコンマ（1,200）の前後と、行頭のコンマも避ける。"""
    before, after = text[i - 1], text[i]
    if before == "（":  # 行の終わりに、開くかっこだけを残さない
        return True
    if before.isdigit() and after.isdigit():
        return True
    if after in ",.%、。）" or (before == "." and after.isdigit()):
        return True
    rest = text[i : i + 4]
    return before in ",." and len(rest) >= 3 and rest[:3].isdigit() and (len(rest) == 3 or not rest[3].isdigit())


def table(lines: list[str], layout: Layout = STANDARD) -> tuple[int, list[str]]:
    """表の文字の大きさと、折り返した行。全部が入る、いちばん大きい字にする（買い目を途中で切らない）。"""
    for size in range(layout.table_size, TABLE_MIN - 1, -2):
        rows = [part for line in lines for part in wrap(line, layout.table_width // size, HALF)]
        if len(rows) * _line_height(size) <= layout.table_height:
            return size, rows
    shown = layout.table_height // _line_height(TABLE_MIN)
    return TABLE_MIN, [*rows[: shown - 1], "…（続きは省略）"]


def subtitle_rows(text: str, layout: Layout = STANDARD) -> tuple[int, list[str]]:
    """字幕の文字の大きさと、折り返した行。2行に入る、いちばん大きい字にする。"""
    text = text.replace("\n", " ")
    for size in range(layout.subtitle_size, SUBTITLE_MIN - 1, -2):
        rows = wrap(text, SUBTITLE_WIDTH // size)
        if len(rows) <= SUBTITLE_ROWS:
            break
    return size, rows[:SUBTITLE_ROWS]


def _line_height(size: int) -> int:
    return round(size * 1.35)


def background(card: Card, layout: Layout = STANDARD, picture: Image.Image | None = None) -> Image.Image:
    """立ち絵と字幕のない画面。上に見出し、まん中（2人の間）に表。picture は背景の画像（画面と同じ大きさ）。"""
    img = Image.new("RGB", (W, H), rgb(layout.background_color))
    size, rows = table(card.lines, layout)
    if picture is not None and layout.use_background:
        img.paste(picture)
        if rows:  # 画像の上でも読めるよう、表の下に白い板を敷く
            panel = Image.new("L", (W, H), 0)
            bottom = min(TABLE_TOP + len(rows) * _line_height(size) + 15, TABLE_TOP + layout.table_height)
            ImageDraw.Draw(panel).rectangle(
                (layout.table_left - 10, TABLE_TOP - 15, layout.table_left + layout.table_width + 10, bottom),
                fill=round(255 * layout.panel / 100),
            )
            img.paste(WHITE, mask=panel)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W, 130), fill=rgb(layout.header_color))
    draw.text((60, 30), card.heading, font=_font(64), fill=WHITE)
    draw.text((W - 40, 65), CREDIT, font=_font(28), fill=_credit_color(layout), anchor="rm")
    y = TABLE_TOP
    body = _font(size)
    for row in rows:
        draw.text((layout.table_left, y), row, font=body, fill=DARK)
        y += _line_height(size)
    return img


def _credit_color(layout: Layout) -> tuple[int, int, int]:
    """クレジットは必ず出す。帯の色を変えたときは、読めるよう白にする。"""
    return (220, 236, 220) if layout.header_color == STANDARD.header_color else WHITE


def _scaled(pose: Image.Image, layout: Layout = STANDARD) -> Image.Image:
    """決まった高さにする。幅の広い絵は、表に重ならない幅まで縮める。"""
    height = CHARACTER_HEIGHT * layout.character_scale / 100
    scale = min(height / pose.height, layout.character_width / pose.width)
    return pose.resize((round(pose.width * scale), round(pose.height * scale)), Image.Resampling.LANCZOS)


def compose(
    base: Image.Image,
    subtitle: str,
    pose: Image.Image | None,
    speaker: str = SPEAKER,
    other: Image.Image | None = None,
    layout: Layout = STANDARD,
) -> Image.Image:
    """画面に立ち絵と字幕（下、ふちどり）を重ねる。pose は話し手、other は聞き手の絵。

    標準では、めたんは左、ずんだもんは右に立つ（話し手が変わっても同じ）。字幕の上に話し手の名前を出す。
    """
    img = base.copy()
    mine = {speaker: pose, (PARTNER if speaker == SPEAKER else SPEAKER): other}
    for name, drawing in mine.items():
        if drawing is None or not layout.characters:
            continue
        c = _scaled(drawing, layout)
        x = SIDE if name == layout.left else W - SIDE - c.width
        img.paste(c, (x, CHARACTER_TOP + CHARACTER_HEIGHT - c.height), c)  # 縮めた絵も、足元の高さをそろえる
    draw = ImageDraw.Draw(img)
    edge = layout.speaker_color(speaker)  # 名前も字で出す（色だけで話し手を伝えない）
    size, parts = subtitle_rows(subtitle, layout)
    sub = _font(size)
    top = H - 70 - (len(parts) - 1) * layout.line - size
    tag = _font(36)
    box = draw.textbbox((W // 2, top - 14), speaker, font=tag, anchor="ms")
    draw.rounded_rectangle((box[0] - 18, box[1] - 8, box[2] + 18, box[3] + 10), radius=12, fill=edge)
    draw.text((W // 2, top - 14), speaker, font=tag, fill=WHITE, anchor="ms")
    for i, part in enumerate(parts):
        y = H - 70 - (len(parts) - 1 - i) * layout.line
        draw.text((W // 2, y), part, font=sub, fill=WHITE, anchor="ms", stroke_width=8, stroke_fill=edge)
    return img


def slide(
    card: Card,
    subtitle: str,
    pose: Image.Image | None,
    speaker: str = SPEAKER,
    other: Image.Image | None = None,
    layout: Layout = STANDARD,
    picture: Image.Image | None = None,
) -> Image.Image:
    """1つのセリフの画面（1枚絵）。"""
    return compose(background(card, layout, picture), subtitle, pose, speaker, other, layout)


# ---- 素材。画面から取り込んだもの（uploads）を先に使い、なければ利用者がフォルダに置いたもの（asset_dir）を使う

BACKGROUND_FOLDER, BACKGROUND_FILE = "背景", "background.jpg"


def cast_folder(asset_dir: Path, name: str) -> Path:
    """話し手の素材のフォルダ。ずんだもんは、前の置き方（ASSET_DIR の直下）も読む。"""
    old = (character.MANIFEST, character.STILL, character.CREDIT_FILE)
    root_has = any((asset_dir / name).exists() for name in old)
    if name == SPEAKER and root_has:
        return asset_dir
    return asset_dir / CAST[name].folder


def load_character(asset_dir: Path) -> Character | None:
    return character.load(asset_dir)


def folder_of(asset_dir: Path, uploads: Path | None, name: str) -> Path:
    """使う立ち絵のフォルダ。"""
    if uploads and character.exists(uploads / CAST[name].folder):
        return uploads / CAST[name].folder
    return cast_folder(asset_dir, name)


def load_cast(asset_dir: Path, uploads: Path | None = None) -> dict[str, Character | None]:
    """話し手ごとの立ち絵。置いていなければ None（その人は字幕と声だけ）。"""
    return {name: load_character(folder_of(asset_dir, uploads, name)) for name in CAST}


def background_credit(uploads: Path) -> str:
    """背景の画像の作者の表記。画像がなければ空。"""
    folder = uploads / BACKGROUND_FOLDER
    return credit_of(folder) if (folder / BACKGROUND_FILE).is_file() else ""


def load_background(uploads: Path | None) -> Image.Image | None:
    """背景の画像。取り込むときに、画面と同じ大きさにしてある。"""
    path = uploads / BACKGROUND_FOLDER / BACKGROUND_FILE if uploads else None
    return Image.open(path).convert("RGB").resize((W, H)) if path and path.is_file() else None


# ---- 組み立て


def segment_command(frames: Path, voice: Path, out: Path, length: float, gap: float = GAP) -> list[str]:
    """画の並び（ffconcat）と音声1つから、1つのセリフの動画を作る。"""
    return [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(frames),
        "-i", str(voice),
        "-af", f"apad=pad_dur={gap}",
        "-t", f"{length + gap:.2f}",
        "-vf", f"fps={FPS},format=yuv420p",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        str(out),
    ]  # fmt: skip


def frames_listing(names: list[tuple[str, float]]) -> str:
    """ffmpeg の concat 用の一覧。最後の画は、長さを効かせるため2度書く。"""
    lines = ["ffconcat version 1.0"]
    for name, length in names:
        lines += [f"file '{name}'", f"duration {length:.4f}"]
    if names:
        lines.append(f"file '{names[-1][0]}'")
    return "\n".join(lines) + "\n"


def concat_command(listing: Path, out: Path) -> list[str]:
    return [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(listing),
        "-c",
        "copy",
        str(out),
    ]


def run_ffmpeg(command: list[str], timeout: int = 600) -> None:
    try:
        # 秘密の値（YouTube のクライアントなど）を ffmpeg に渡さない
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as error:
        raise RenderError("ffmpeg が見つかりません。APIとworkerの入れ物を作り直してください") from error
    except subprocess.TimeoutExpired as error:
        raise RenderError("ffmpeg の処理が終わりませんでした") from error
    except subprocess.CalledProcessError as error:
        raise RenderError(f"ffmpeg で動画を作れませんでした：{error.stderr[-300:]}") from error


def _run(command: list[str]) -> None:
    run_ffmpeg(command)


@dataclass(frozen=True)
class Built:
    file: Path
    duration: float
    chapters: list[tuple[float, str]]  # 場面の始まり（秒）と見出し


@dataclass(frozen=True)
class Spoken:
    """1つのセリフ。"""

    speaker: str
    text: str
    wav: bytes
    length: float


def _frames(
    work: Path,
    n: int,
    card: Card,
    said: Spoken,
    t: float,
    cast: dict[str, Character | None],
    layout: Layout = STANDARD,
    picture: Image.Image | None = None,
    gap: float = GAP,
) -> list[tuple[str, float]]:
    """1つのセリフの画を作り、(ファイル名, 長さ) を返す。同じ形の画は1度だけ作る。

    話し手は声の大きさで口を動かす。聞き手は口を閉じ、まばたきだけする。
    """
    base = background(card, layout, picture)
    cast = cast if layout.characters else {}
    me = cast.get(said.speaker)
    you = cast.get(PARTNER if said.speaker == SPEAKER else SPEAKER)

    def draw(eyes: str, mouth: str, other_eyes: str) -> Image.Image:
        return compose(
            base,
            said.text,
            me.pose(card.mood, eyes, mouth) if me else None,
            said.speaker,
            you.pose(card.mood, other_eyes, "closed") if you else None,
            layout,
        )

    if not any(c is not None and c.animated for c in (me, you)):
        name = f"{n:03}.png"
        draw("open", "closed", "open").save(work / name)
        return [(name, said.length + gap)]
    made: dict[tuple[str, str, str], str] = {}
    out = []
    for eyes, mouth, other_eyes, sec in character.duet_timeline(said.wav, said.length + gap, offset=t):
        key = (eyes, mouth, other_eyes)
        if key not in made:
            made[key] = f"{n:03}_{eyes}_{other_eyes}_{mouth}.png"
            draw(*key).save(work / made[key])
        out.append((made[key], sec))
    return out


def speak(
    text: str, speaker: str, style: dict, readings: dict[str, str], accents: dict[str, int] | None = None
) -> bytes:
    """話し手の声で読み上げる。style は話し方（character.json の voice と、画面で決めた値）。readings は登録した読み方で、声だけに使う。

    accents は読み方のアクセント。動画を作る間に画面で試し聞きしても混ざらないよう、セリフごとに辞書を合わせる。
    None なら辞書に触らない。
    """
    if accents is not None:
        use_dictionary(accents)
    said = reading.apply(text, readings)
    return synthesize(said, speaker=style.get("speaker", CAST[speaker].voice), style=style)


def _voice_for(
    cast: dict[str, Character | None],
    readings: dict[str, str] | None = None,
    sound: Sound = STANDARD_SOUND,
    accents: dict[str, int] | None = None,
) -> Callable[[str, str], bytes]:
    """話し手ごとの声。画面で決めた話し方、なければ立ち絵の character.json の voice を使う。"""

    def voice(text: str, speaker: str) -> bytes:
        chara = cast.get(speaker)
        return speak(text, speaker, sound.style(speaker, chara.voice if chara else {}), readings or {}, accents)

    return voice


def _music(asset_dir: Path, scenes: list[tuple[str, float]], work: Path, uploads: Path | None = None) -> Path | None:
    """場面に合わせた BGM の音声。曲が1つも置いていなければ None（BGM なし）。"""
    found = bgm.find(asset_dir, uploads)
    if not found:
        return None
    pieces = []
    for i, run in enumerate(bgm.runs(scenes)):
        piece = work / f"bgm_{i:03}.wav"
        _run(bgm.piece_command(found.get(run.kind), run.length, piece))
        pieces.append(piece)
    listing = work / "bgm.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in pieces), encoding="utf-8")
    music = work / "bgm.wav"
    _run(concat_command(listing, music))
    return music


def build(
    cards: list[Card],
    scenes: dict[str, list[str]],
    work: Path,
    out: Path,
    asset_dir: Path,
    log: Callable[[str], None] = lambda _: None,
    voice: Callable[[str, str], bytes] | None = None,
    layout: Layout = STANDARD,
    uploads: Path | None = None,
    readings: dict[str, str] | None = None,
    sound: Sound = STANDARD_SOUND,
    accents: dict[str, int] | None = None,
) -> Built:
    """場面ごとにセリフを読み上げ、1本の MP4 にする。立ち絵の差分があれば、口と目を動かす。

    scenes は場面の id → セリフ（{speaker, text}。昔の台本は文字列だけ）。BGM があれば最後に重ねる。
    voice は (言うこと, 話し手) → WAV。uploads は画面から取り込んだ素材、readings は言葉の読み方（声だけに使う）。
    sound は話し方・セリフの間・BGM の大きさ、accents は読み方のアクセント。
    """
    cast = load_cast(asset_dir, uploads)
    picture = load_background(uploads)
    voice = voice or _voice_for(cast, readings, sound, accents)
    work.mkdir(parents=True, exist_ok=True)
    total = sum(len(scenes[c.id]) for c in cards)
    parts, chapters, lengths, t, n = [], [], [], 0.0, 0
    for card in cards:
        chapters.append((t, card.heading))
        start = t
        said_here = as_lines(scenes[card.id])
        for i, (speaker, text) in enumerate(said_here):
            n += 1
            log(f"読み上げと画面を作っています（{n}/{total}）")
            wav = voice(text, speaker)
            said = Spoken(speaker, text, wav, seconds(wav))
            (work / f"{n:03}.wav").write_bytes(wav)
            listing = work / f"{n:03}.txt"
            frames = _frames(work, n, card.page(i, len(said_here)), said, t, cast, layout, picture, sound.gap)
            listing.write_text(frames_listing(frames), encoding="utf-8")
            _run(segment_command(listing, work / f"{n:03}.wav", work / f"{n:03}.mp4", said.length, sound.gap))
            parts.append(work / f"{n:03}.mp4")
            t += said.length + sound.gap
        lengths.append((card.bgm, t - start))
    log("動画をつないでいます")
    listing = work / "list.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    music = _music(asset_dir, lengths, work, uploads) if sound.bgm_volume else None
    if music is None:
        _run(concat_command(listing, out))
    else:
        joined = work / "joined.mp4"
        _run(concat_command(listing, joined))
        log("BGM を重ねています")
        _run(bgm.mix_command(joined, music, out, sound.bgm_volume))
    return Built(out, round(t, 1), chapters)


def sample(lines: list[tuple[str, str]], voice: Callable[[str, str], bytes], sound: Sound, music: Path | None) -> bytes:
    """声と BGM の見本（WAV）。lines は（話し手, 言うこと）。動画と同じ間・同じ大きさで重ねる。"""
    said = [voice(text, speaker) for speaker, text in lines]
    joined = io.BytesIO()
    with wave.open(joined, "wb") as out:
        for i, wav in enumerate(said):
            with wave.open(io.BytesIO(wav)) as f:
                if i == 0:
                    out.setparams(f.getparams())
                silence = b"\0" * (round(f.getframerate() * sound.gap) * f.getsampwidth() * f.getnchannels())
                out.writeframes(f.readframes(f.getnframes()) + silence)
    if music is None or not sound.bgm_volume:
        return joined.getvalue()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "voice.wav").write_bytes(joined.getvalue())
        _run(bgm.piece_command(music, seconds(joined.getvalue()), work / "bgm.wav"))
        _run(bgm.sample_command(work / "voice.wav", work / "bgm.wav", work / "sample.wav", sound.bgm_volume))
        return (work / "sample.wav").read_bytes()


# ---- 説明欄


def timestamp(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    return f"{m}:{s:02}"


def description(
    date: str,
    style: str,
    chapters: list[tuple[float, str]],
    character_credit: str = "",
    kind: str = "予想",
    music: list[str] | None = None,
    picture: str = "",
) -> str:
    """YouTube の説明欄。目次（チャプター）は、YouTube の条件（0:00 から3つ以上、各10秒以上）を満たすときだけ付ける。"""
    lines = [f"{japanese_date(date)}の{kind}（{style}）を、{SPEAKER}と{PARTNER}が解説します。", ""]
    starts = [s for s, _ in chapters]
    long_enough = all(b - a >= 10 for a, b in itertools.pairwise(starts))
    if len(chapters) >= 3 and starts[0] == 0 and long_enough:
        lines += ["■ 目次", *(f"{timestamp(s)} {name}" for s, name in chapters), ""]
    lines += ["■ ご注意", *(f"・{x}" for x in NOTICE), ""]
    lines += ["■ クレジット", CREDIT]
    if character_credit:
        lines.append(f"立ち絵：{character_credit}")
    lines += [f"BGM：{x}" for x in music or []]
    if picture:
        lines.append(f"背景：{picture}")
    return "\n".join(lines)


def credit_of(folder: Path) -> str:
    """1人分の立ち絵の作者の表記。credit.txt の1行目、なければ character.json の credit。"""
    path = folder / character.CREDIT_FILE
    text = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    if text:
        return text.splitlines()[0].strip()
    chara = character.load(folder)
    return chara.credit if chara else ""


def character_credit(asset_dir: Path, uploads: Path | None = None) -> str:
    """立ち絵の作者の表記。2人分あれば、名前を付けて並べる。"""
    found = {name: c for name in CAST if (c := credit_of(folder_of(asset_dir, uploads, name)))}
    if len(found) <= 1:
        return next(iter(found.values()), "")
    return "、".join(f"{name}：{c}" for name, c in found.items())
