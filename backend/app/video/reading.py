"""言葉の読み方（ADR 0021）。登録した言葉だけを、読み上げるときにカタカナへ置き換える。字幕と台本は変えない。

通信もDBも使わない。アクセントは、VOICEVOX の辞書に写して効かせる（dictionary.py、ADR 0027）。
"""

import re
import unicodedata
from collections.abc import Iterable

MAX_WORD, MAX_READING = 40, 60
# 全角の英数字は、半角と同じ言葉とみなす。ほかの文字は変えない
NARROW = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F) if chr(code - 0xFEE0).isalnum()}
KATAKANA = re.compile(r"[ァ-ヴー]+")
# VOICEVOX が辞書に受け取らない並び（小さいかなの続きと、「クヮ」「グヮ」ではない「ヮ」）
BAD_KANA = re.compile(r"[ァィゥェォャュョヮッ][ァィゥェォャュョヮ]|ッッ|(?<![クグ])(?<!^)ヮ")
# 1拍のかな。VOICEVOX 0.26.2 の数え方と同じ（frontend/lib/accent.ts にも同じものがある）
MORA = re.compile(
    r"[イキギシジチヂニヒビピミリテデヴ]ェ|[キギシジチヂニヒビピミリテデヴ][ャュョ]|[キギニヒビピミリテデスズ]ィ"
    r"|[トド]ゥ|[クグ][ァィゥェォヮ]|[ツフヴ][ァィェォ]|ウ[ィゥェォ]|."
)
# 読み方の候補にする言葉：漢字で始まる2文字以上の続きと、英字の続き。かなと数字は読み間違えにくいので拾わない
CANDIDATE = re.compile(r"[\u3400-\u9fff][\u3400-\u9fff々〆ヶヵ]+|[A-Za-z]+")


class BadReading(ValueError):
    """画面にそのまま出せる、登録できない理由。"""


def narrow(text: str) -> str:
    return text.translate(NARROW)


def clean(word: str, reading: str) -> tuple[str, str]:
    """登録する形にそろえる。読み方はひらがなでも受け取り、カタカナにする（「は」を「わ」と読ませないため）。"""
    word = narrow(word.strip())
    kana = unicodedata.normalize("NFKC", re.sub(r"\s+", "", reading))
    kana = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゔ" else c for c in kana)
    if not word or len(word) > MAX_WORD or "\n" in word:
        raise BadReading(f"言葉は、1〜{MAX_WORD}文字で入れてください")
    if re.fullmatch(r"[\d,.+\-%]+", word):
        # 馬番や金額の読みを変えると、声と画面の数字が食い違う
        raise BadReading("数字だけの言葉は登録できません（「3連単」のように、前後の文字も入れてください）")
    if len(kana) > MAX_READING or not KATAKANA.fullmatch(kana):
        raise BadReading(f"読み方は、ひらがなかカタカナで、1〜{MAX_READING}文字で入れてください")
    if BAD_KANA.search(kana):
        raise BadReading("読み方に、VOICEVOX が読めない小さいかなの並びがあります")
    return word, kana


def moras(kana: str) -> list[str]:
    """読み方を拍に分ける。「キャット」は「キャ・ッ・ト」。"""
    return MORA.findall(kana)


def check_accent(kana: str, accent: int | None) -> int | None:
    """声が下がる所。0 は下がらない、n は n 拍めの後で下がる、None は VOICEVOX に任せる。"""
    if accent is not None and not 0 <= accent <= len(moras(kana)):
        raise BadReading("アクセントの下がる所が、読み方の長さと合いません。選び直してください")
    return accent


def _pattern(word: str) -> str:
    """数字や英字の途中には当てない（「3番」を「13番」に、「AI」を「MAIN」に当てない）。"""
    before = r"(?<![\d.,])" if word[0].isdigit() else r"(?<![A-Za-z])" if word[0].isascii() else ""
    after = r"(?![\d.,]*\d)" if word[-1].isdigit() else r"(?![A-Za-z])" if word[-1].isascii() else ""
    return before + re.escape(word) + after


def apply(text: str, readings: dict[str, str]) -> str:
    """読み上げる文にする。長い言葉を先に当て、置き換えた所には重ねて当てない。"""
    if not readings:
        return text
    words = sorted(readings, key=lambda w: (-len(w), w))
    return re.sub("|".join(_pattern(w) for w in words), lambda found: readings[found[0]], narrow(text))


def candidates(lines: Iterable[str], readings: dict[str, str]) -> list[dict]:
    """まだ読み方を登録していない言葉を、よく出る順に並べる。[{word, count, example（出てくるセリフ）}]

    文法は見ない。漢字の続きをそのまま1つの言葉とするので、「大穴狙い」は「大穴狙」になる。
    """
    found: dict[str, dict] = {}
    for line in lines:
        for word in CANDIDATE.findall(narrow(apply(line, readings))):  # 登録した所は、もうカタカナになっている
            if len(word) <= MAX_WORD:
                found.setdefault(word, {"word": word, "count": 0, "example": line})["count"] += 1
    return sorted(found.values(), key=lambda c: -c["count"])
