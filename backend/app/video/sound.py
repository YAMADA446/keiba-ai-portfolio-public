"""動画の声の話し方・セリフの間・BGM の大きさ（ADR 0023）。通信もDBも使わない。

話者（だれの声か）は変えられない。「VOICEVOX:ずんだもん」のクレジットと食い違うため。
"""

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.video.cards import PARTNER, SPEAKER


class Voice(BaseModel):
    """1人の話し方。どれも 100（高さは 0）が VOICEVOX のふつうの声。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    speed: int = Field(100, ge=70, le=160)  # 速さ（%）
    pitch: int = Field(0, ge=-10, le=10)  # 声の高さ。VOICEVOX の値の100倍
    intonation: int = Field(100, ge=0, le=200)  # 抑揚（%）
    volume: int = Field(100, ge=50, le=150)  # 音量（%）


# 項目 → VOICEVOX での名前（どれも100分の1にして渡す）
VOICEVOX = {"speed": "speedScale", "pitch": "pitchScale", "intonation": "intonationScale", "volume": "volumeScale"}


class Sound(BaseModel):
    """初めの値は、設定ができる前と同じ音。声が None なら、立ち絵の character.json の話し方のまま。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    zundamon: Voice | None = None
    metan: Voice | None = None
    gap_ms: int = Field(350, ge=100, le=1500)  # セリフの後の間（ミリ秒）
    bgm_volume: int = Field(15, ge=0, le=40)  # 声に対する BGM の大きさ（%）。0 なら流さない

    @property
    def gap(self) -> float:
        return self.gap_ms / 1000

    def style(self, speaker: str, placed: dict) -> dict:
        """VOICEVOX に渡す話し方。placed は character.json の voice で、話者の番号はそのまま使う。"""
        voice = self.zundamon if speaker == SPEAKER else self.metan
        if voice is None:
            return placed
        return placed | {name: getattr(voice, key) / 100 for key, name in VOICEVOX.items()}


STANDARD = Sound()


def voice_from(placed: dict) -> Voice:
    """character.json の話し方を、画面のつまみの値にする。範囲の外は端の値、読めない値はふつうの声にする。"""
    values = {}
    for key, name in VOICEVOX.items():
        low, high = (getattr(m, x) for m, x in zip(Voice.model_fields[key].metadata, ("ge", "le"), strict=True))
        try:
            values[key] = min(high, max(low, round(float(placed[name]) * 100)))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return Voice(**values)


def filled(sound: Sound, placed: dict[str, dict]) -> Sound:
    """画面に出す形。まだ決めていない声に、立ち絵の話し方を入れる。placed は話し手の名前 → voice。"""
    return sound.model_copy(
        update={
            "zundamon": sound.zundamon or voice_from(placed[SPEAKER]),
            "metan": sound.metan or voice_from(placed[PARTNER]),
        }
    )


NAMES = {
    "zundamon": SPEAKER,
    "metan": PARTNER,
    "speed": "速さ",
    "pitch": "声の高さ",
    "intonation": "抑揚",
    "volume": "音量",
    "gap_ms": "セリフの間",
    "bgm_volume": "BGMの大きさ",
}


class BadSound(ValueError):
    """画面にそのまま出せる、使えない理由。"""


def read(settings: dict) -> Sound:
    try:
        return Sound.model_validate(settings)
    except ValidationError as error:
        first = error.errors()[0]
        field = "の".join(NAMES.get(str(x), str(x)) for x in first["loc"])
        limits = {"greater_than_equal": "小さすぎます", "less_than_equal": "大きすぎます"}
        raise BadSound(f"{field}：{limits.get(first['type'], '使えない値です')}") from error
