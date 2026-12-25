"""動画の台本を、利用者が画面で直す（ADR 0022）。AIは使わない。

AIが書いた台本と同じ検査に通ったときだけ残す。数字・馬番・買い目の表はプログラムが出すので、ここでは変えられない。
"""

import hashlib
import json

from sqlalchemy.orm import Session

from app.models import VideoRow
from app.services import video_settings, videos
from app.video.cards import Card
from app.video.script import (
    MAX_CHARS,
    MAX_LINES,
    MAX_TITLE,
    ScriptOut,
    as_lines,
    problems,
    read_script,
    stored,
)


class BadScript(Exception):
    """画面にそのまま出せる、直す所。1行に1つ。"""


def _version(script: dict) -> str:
    text = json.dumps([script["title"], script["scenes"]], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _lines(raw: list) -> list[dict]:
    """昔の台本（文字列だけ）も、話し手つきの形にそろえる。"""
    return [{"speaker": speaker, "text": text} for speaker, text in as_lines(raw)]


def cards_of(session: Session, video: VideoRow) -> list[Card]:
    """台本と同じ場面。画面に出る見出しと表が入っている。"""
    if not video.script:
        raise videos.NotReady("台本がまだありません")
    found = videos.cards_of(session, video)
    if {card.id for card in found} != set(video.script["scenes"]):
        raise videos.NotReady("台本を書いた後で、場面が変わりました。もう一度「動画を作る」を押してください")
    return found


def view(session: Session, video: VideoRow) -> dict:
    """場面ごとの、画面に出る表とセリフ。original はAIが書いた台本（直していなければ None）。"""
    found, script = cards_of(session, video), video.script
    original = script.get("original")

    def shown(source: dict) -> dict:
        return {"title": source["title"], "scenes": {c.id: _lines(source["scenes"][c.id]) for c in found}}

    return dict(
        id=video.id,
        version=_version(script),
        scenes=[dict(id=c.id, heading=c.heading, table=c.lines) for c in found],
        script=shown(script),
        original=shown(original) if original else None,
        pending=videos.is_pending(video),
        made=bool(video.file),  # 動画を一度でも作ったか
        gap_ms=video_settings.current_sound(session).gap_ms,  # 試し見で、セリフの後に空ける間
        busy=videos.busy(session, video.plan_id),
        limits=dict(lines=MAX_LINES, chars=MAX_CHARS, title=MAX_TITLE),
    )


def _check(found: list[Card], title: str, scenes: list[dict]) -> ScriptOut:
    """AIの台本と同じ検査。場面は、id ではなく画面の見出しで伝える。"""
    headings = {card.id: card.heading for card in found}
    wrong = [
        f"{headings.get(scene['id'], scene['id'])}：セリフは1〜{MAX_LINES}個にしてください"
        for scene in scenes
        if not 1 <= len(scene["lines"]) <= MAX_LINES
    ]
    if wrong:
        raise BadScript("\n".join(wrong))
    data = {"title": title, "scenes": scenes}
    try:
        out = ScriptOut.model_validate(data)
    except ValueError as error:
        raise BadScript("台本の形が正しくありません") from error
    for text in dict.fromkeys(problems(found, out)):
        scene, colon, rest = text.partition("：")
        wrong.append(f"{headings[scene]}：{rest}" if colon and scene in headings else text)
    if wrong:
        raise BadScript("\n".join(wrong))
    return read_script(found, data)


def save(session: Session, video: VideoRow, title: str, scenes: list[dict], version: str) -> None:
    """直した台本を残す。AIが書いた台本は、初めて直したときに original として取っておく。"""
    found, before = cards_of(session, video), video.script
    videos.check_changeable(session, video)  # 作っている動画・上げている動画と、台本が食い違わないように
    if version != _version(before):
        raise videos.NotReady("ほかの画面で、台本が変わっています。画面を読み直してから直してください")
    trimmed = [
        {**scene, "lines": [{**x, "text": " ".join(x["text"].split())} for x in scene["lines"]]} for scene in scenes
    ]
    out = _check(found, title.strip(), trimmed)
    said = {"title": out.title, "order": [s.id for s in out.scenes], "scenes": stored(out)}
    old = {k: _lines(v) for k, v in before["scenes"].items()}
    if said["title"] == before["title"] and said["scenes"] == old:
        return
    first = before.get("original") or {"title": before["title"], "scenes": old}
    after = dict(said)
    if (said["title"], said["scenes"]) != (first["title"], first["scenes"]):
        after["original"] = first
    if before.get("pending") or said["scenes"] != old:  # 題名だけなら、動画の中身は変わらない
        after["pending"] = True
    video.script, video.title = after, out.title
    session.flush()
