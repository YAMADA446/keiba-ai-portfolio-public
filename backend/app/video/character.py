"""立ち絵。表情・目・口の差分を読み、音声の大きさで口を動かし、ときどきまばたきさせる（ADR 0011）。

素材のフォルダ（ASSET_DIR）の置き方は2通り。
1. character.json と差分（{表情}_{目}_{口}.png）。scripts/psd_character.py（PSD から）か
   scripts/face_character.py（表情ちがいの絵から）で作る
2. zundamon.png だけ。口も目も動かない1枚絵

素材は利用者が配布元から入手して置く（Gitに入れない）。docs/video.md を参照。
"""

import array
import io
import json
import re
import wave
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

MANIFEST = "character.json"
STILL = "zundamon.png"
CREDIT_FILE = "credit.txt"
NORMAL_FILE = "normal_open_closed.png"  # ふつうの表情・目を開く・口を閉じる
EYES = ("open", "closed")
MOUTHS = ("closed", "half", "open")
LIP_FPS = 15  # 口の形を変える細かさ（1秒あたり）
BLINK_EVERY = 3.2  # まばたきの間隔（秒）
BLINK_FRAMES = 2  # 目を閉じている長さ（LIP_FPS の枠の数）


@dataclass
class Character:
    name: str = ""
    credit: str = ""
    voice: dict = field(default_factory=dict)  # VOICEVOX の話者と話し方
    images: dict[tuple[str, str, str], Image.Image] = field(default_factory=dict)  # (表情, 目, 口) → 絵

    @property
    def animated(self) -> bool:
        return len(self.images) > 1

    def pose(self, mood: str, eyes: str, mouth: str) -> Image.Image:
        """その表情がなければ normal、口や目の差分がなければ動かさない。"""
        for key in ((mood, eyes, mouth), ("normal", eyes, mouth), ("normal", "open", "closed")):
            if key in self.images:
                return self.images[key]
        return next(iter(self.images.values()))


def exists(folder: Path) -> bool:
    """立ち絵として使えるか（差分か、1枚絵がある）。"""
    return (folder / STILL).is_file() or (folder / MANIFEST).is_file()


def voice_of(folder: Path) -> dict:
    """character.json の声の設定。絵は読まない。"""
    path = folder / MANIFEST
    voice = json.loads(path.read_text(encoding="utf-8")).get("voice") if path.is_file() else None
    return voice if isinstance(voice, dict) else {}


def still_of(folder: Path, mood: str = "normal") -> Path | None:
    """目を開けて口を閉じた絵のファイル。その表情がなければ、ふつうの表情にする。mood はプログラムが決めた名前。"""
    names = (f"{mood}_open_closed.png", NORMAL_FILE, STILL)
    return next((path for name in names if (path := folder / name).is_file()), None)


def load_still(folder: Path, mood: str = "normal") -> Image.Image | None:
    """1枚だけを読む（レイアウトの見本と、動画の試し見用）。"""
    path = still_of(folder, mood)
    return Image.open(path).convert("RGBA") if path else None


def load(asset_dir: Path) -> Character | None:
    """素材のフォルダから立ち絵を読む。何もなければ None（立ち絵なしで作る）。"""
    credit_file = asset_dir / CREDIT_FILE
    text = credit_file.read_text(encoding="utf-8").strip() if credit_file.exists() else ""
    credit = text.splitlines()[0].strip() if text else ""
    manifest = asset_dir / MANIFEST
    if manifest.exists():
        info = json.loads(manifest.read_text(encoding="utf-8"))
        images = {}
        moods = [m for m in info.get("moods", ["normal"]) if isinstance(m, str) and re.fullmatch(r"[a-z0-9_]+", m)]
        for mood in moods:  # 表情の名前はファイル名になる。英小文字・数字・_ だけを使う
            for eyes in EYES:
                for mouth in MOUTHS:
                    path = asset_dir / f"{mood}_{eyes}_{mouth}.png"
                    if path.exists():
                        images[(mood, eyes, mouth)] = Image.open(path).convert("RGBA")
        if images:
            return Character(info.get("name", ""), credit or info.get("credit", ""), info.get("voice", {}), images)
    still = asset_dir / STILL
    if still.exists():
        return Character("", credit, {}, {("normal", "open", "closed"): Image.open(still).convert("RGBA")})
    return None


# ---- 口と目の動き


def loudness(wav: bytes, fps: int = LIP_FPS) -> list[float]:
    """1枠ごとの音の大きさ（0〜1）。16ビットの WAV だけを読む（VOICEVOX の出力）。"""
    with wave.open(io.BytesIO(wav)) as f:
        rate, channels, width = f.getframerate(), f.getnchannels(), f.getsampwidth()
        raw = f.readframes(f.getnframes())
    if width != 2:
        return []
    samples = array.array("h", raw)
    step = max(1, rate * channels // fps)
    out = []
    for start in range(0, len(samples), step):
        chunk = samples[start : start + step]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5 if chunk else 0.0
        out.append(rms / 32768)
    peak = max(out, default=0.0)
    return [x / peak for x in out] if peak > 0 else out


def mouths(levels: list[float]) -> list[str]:
    """音の大きさから口の形を決める。小さいと閉じ、中くらいで半開き、大きいと開く。"""
    return ["closed" if x < 0.15 else "half" if x < 0.45 else "open" for x in levels]


def eyes_at(frame: int, offset: float = 0.0, fps: int = LIP_FPS) -> str:
    """決まった間隔でまばたきする。offset は動画の始まりからの秒（セリフをまたいで間隔をそろえる）。"""
    period = round(BLINK_EVERY * fps)
    return "closed" if (round(offset * fps) + frame) % period < BLINK_FRAMES else "open"


def timeline(wav: bytes, total: float, offset: float = 0.0) -> list[tuple[str, str, float]]:
    """(目, 口, 長さ秒) の並び。同じ形が続くところは1つにまとめる。total は間を含めた長さ。"""
    shapes = mouths(loudness(wav))
    frames = max(1, round(total * LIP_FPS))
    out: list[tuple[str, str, float]] = []
    for i in range(frames):
        key = (eyes_at(i, offset), shapes[i] if i < len(shapes) else "closed")
        if out and out[-1][:2] == key:
            out[-1] = (*key, out[-1][2] + 1 / LIP_FPS)
        else:
            out.append((*key, 1 / LIP_FPS))
    return out


OTHER_BLINK_SHIFT = 1.3  # 聞き手のまばたきを、話し手とずらす（秒）


def duet_timeline(wav: bytes, total: float, offset: float = 0.0) -> list[tuple[str, str, str, float]]:
    """2人のとき：(話し手の目, 話し手の口, 聞き手の目, 長さ秒) の並び。聞き手は口を閉じたまま、まばたきだけする。"""
    shapes = mouths(loudness(wav))
    frames = max(1, round(total * LIP_FPS))
    out: list[tuple[str, str, str, float]] = []
    for i in range(frames):
        key = (
            eyes_at(i, offset),
            shapes[i] if i < len(shapes) else "closed",
            eyes_at(i, offset + OTHER_BLINK_SHIFT),
        )
        if out and out[-1][:3] == key:
            out[-1] = (*key, out[-1][3] + 1 / LIP_FPS)
        else:
            out.append((*key, 1 / LIP_FPS))
    return out
