"""VOICEVOX の辞書（ADR 0027）。登録した読み方を、決めたアクセントの1つの言葉として読ませる。

正本はDB。読み上げる直前に写すので、VOICEVOX の入れ物を作り直しても消えない。
辞書に入れる見出しはカタカナの読み方そのもの。言葉の置き換えは reading.py が済ませているので、辞書で読みは変わらない。
"""

import threading
import uuid

import httpx

PRIORITY = 8  # VOICEVOX のすすめる1〜9のうち。5では「エーアイ」のような、もとからある言葉に負ける
SPACE = uuid.UUID("5f0d5c53-2f0c-4c0e-9d0e-6a3b6f0c2a27")  # このアプリが入れた言葉の番号を作るもと
_lock = threading.Lock()


def _key(kana: str) -> str:
    return str(uuid.uuid5(SPACE, kana))


def entry(kana: str, accent: int) -> dict:
    """VOICEVOX の辞書の1件（固有名詞）。"""
    return {
        "surface": kana,
        "priority": PRIORITY,
        "context_id": 1348,
        "part_of_speech": "名詞",
        "part_of_speech_detail_1": "固有名詞",
        "part_of_speech_detail_2": "一般",
        "part_of_speech_detail_3": "*",
        "inflectional_type": "*",
        "inflectional_form": "*",
        "stem": "*",
        "yomi": kana,
        "pronunciation": kana,
        "accent_type": accent,
        "accent_associative_rule": "*",
    }


def sync(client: httpx.Client, accents: dict[str, int]) -> None:
    """VOICEVOX の辞書を accents（読み方 → 下がる所）と同じにする。同じなら何も書かない。

    消すのは、このアプリが入れた言葉だけ。
    """
    wanted = {_key(kana): entry(kana, accent) for kana, accent in accents.items()}
    with _lock:
        reply = client.get("/user_dict")
        reply.raise_for_status()
        have = reply.json()
        changed = {
            key: word
            for key, word in wanted.items()
            if key not in have or any(have[key].get(name) != word[name] for name in ("priority", "accent_type"))
        }
        if changed:
            client.post("/import_user_dict", params={"override": True}, json=changed).raise_for_status()
        for key, word in have.items():
            if key not in wanted and key == _key(word["surface"]):
                client.delete(f"/user_dict_word/{key}").raise_for_status()
