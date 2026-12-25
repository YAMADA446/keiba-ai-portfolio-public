"""動画のレイアウト（ADR 0021）。立ち位置・大きさ・色を決める。通信もDBも使わない。

どの値を選んでも、表・立ち絵・字幕が重ならず、文字が読める範囲だけを受け付ける。
クレジット・見出し・注意書き・数字は、ここでは変えられない。
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from app.video.cards import PARTNER, SPEAKER

W, H = 1920, 1080
SIDE = 30  # 立ち絵と画面の端の間
TABLE_HEIGHT = 640  # 表の高さ（下に字幕が出る）
LINE = 78  # 字幕の行の間
LIGHT, DARK = (255, 255, 255), (24, 32, 28)  # 見出しと字幕の文字、表の文字
READABLE = 4.5  # 文字と下地の明るさの比の下限（WCAG の AA）

Rgb = tuple[int, int, int]


def rgb(text: str) -> Rgb:
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def contrast(a: Rgb, b: Rgb) -> float:
    """2つの色の明るさの比（1〜21）。"""

    def light(color: Rgb) -> float:
        parts = [c / 255 for c in color]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _under_white(text: str) -> str:
    if contrast(rgb(text), LIGHT) < READABLE:
        raise ValueError("白い文字が読みにくい色です。もっと濃い色にしてください")
    return text


def _under_dark(text: str) -> str:
    if contrast(rgb(text), DARK) < READABLE:
        raise ValueError("黒い文字が読みにくい色です。もっと明るい色にしてください")
    return text


Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Deep = Annotated[Hex, AfterValidator(_under_white)]
Pale = Annotated[Hex, AfterValidator(_under_dark)]


class Layout(BaseModel):
    """初めの値が「標準」。前からの見た目（ADR 0020）と同じ。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    left: Literal["四国めたん", "ずんだもん"] = PARTNER  # 左に立つ人。もう1人は右
    characters: bool = True  # 立ち絵を出す
    character_scale: int = Field(100, ge=50, le=100)  # 立ち絵の大きさ（%）。100 より大きいと見出しとクレジットに重なる
    table_width: int = Field(830, ge=600, le=1000)
    table_size: int = Field(46, ge=34, le=64)  # 表の文字の上限。入りきらないときは小さくする
    subtitle_size: int = Field(58, ge=40, le=72)  # 字幕の文字の上限。2行に入らないときは小さくする
    header_color: Deep = "#2e7d32"
    background_color: Pale = "#f5f8f4"
    zundamon_color: Deep = "#205c28"  # 字幕のふちと名前の札
    metan_color: Deep = "#7a2e60"
    use_background: bool = True  # 取り込んだ背景の画像を使う（なければ背景の色）
    panel: int = Field(85, ge=70, le=100)  # 背景の画像の上で、表の下に敷く白い板の濃さ（%）

    @property
    def table_left(self) -> int:
        return (W - self.table_width) // 2

    @property
    def character_width(self) -> int:
        """立ち絵の幅の上限（表に重ねない）。"""
        return self.table_left - SIDE - 10

    @property
    def line(self) -> int:
        """字幕の行の間。"""
        return max(LINE, round(self.subtitle_size * 1.345))

    @property
    def table_height(self) -> int:
        """字幕を大きくした分だけ、表の高さを減らす（重ねない）。"""
        return TABLE_HEIGHT - max(0, self.line + self.subtitle_size - (LINE + 58))

    def speaker_color(self, speaker: str) -> Rgb:
        return rgb(self.zundamon_color if speaker == SPEAKER else self.metan_color)


STANDARD = Layout()
NAMES = {
    "left": "左に立つ人",
    "character_scale": "立ち絵の大きさ",
    "table_width": "表の幅",
    "table_size": "表の文字",
    "subtitle_size": "字幕の文字",
    "header_color": "見出しの帯の色",
    "background_color": "背景の色",
    "zundamon_color": "ずんだもんの字幕の色",
    "metan_color": "四国めたんの字幕の色",
    "panel": "表の下の板の濃さ",
}


class BadLayout(ValueError):
    """画面にそのまま出せる、使えない理由。"""


def read(settings: dict) -> Layout:
    try:
        return Layout.model_validate(settings)
    except ValidationError as error:
        first = error.errors()[0]
        field = str(first["loc"][0]) if first["loc"] else ""
        limits = {"greater_than_equal": "小さすぎます", "less_than_equal": "大きすぎます"}
        why = str(first["ctx"]["error"]) if first["type"] == "value_error" else limits.get(first["type"])
        raise BadLayout(f"{NAMES.get(field, field)}：{why or '使えない値です'}") from error
