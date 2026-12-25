"""予想・レース選び・動画の台本に使うプロンプトの保存と切り替え。

正本はDB（ADR 0009）。版ごとに番号・元にした版・理由を残す。
`プロンプト/予想/` のファイルは、起動のときに一度だけ取り込む入口（seed_from_files）。
DBに1つもなければ、標準のファイルを使う（テストと、取り込む前の状態のため）。
"""

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.llm import prompts, revise
from app.models import Prediction, PromptRow
from app.video import script

KIND = "予想"
PICK_KIND = "レース選び"  # 荒れるレースの選び方（services/picks.py）。人気とオッズを使うので、採点には使わせない
VIDEO_KIND = "動画"  # 解説動画の台本の書き方（services/videos.py。ADR 0018）
log = logging.getLogger(__name__)


class NoPrompt(Exception):
    """使えるプロンプトがない。画面にそのまま出せる説明。"""


@dataclass(frozen=True)
class Prompt:
    id: int | None  # None は標準のファイル
    name: str
    text: str

    @property
    def hash(self) -> str:
        return prompts.hash_of(self.text)


def default() -> Prompt | None:
    """標準のファイル。ないか、取り込みと同じ検査に通らなければ None（採点に使わない）。"""
    try:
        text = prompts.rules()
    except FileNotFoundError:
        return None
    if found := prompts.problems(text):
        log.warning("標準のファイルは検査に通らないので使いません：%s", "／".join(found))
        return None
    return Prompt(None, prompts.DEFAULT_NAME, text)


def _fallback(kind: str) -> Prompt | None:
    """DBに使う版がないときの標準。予想はファイル、動画はプログラムに書いてある初版。"""
    if kind == VIDEO_KIND:
        return Prompt(None, script.SYSTEM_NAME, script.SYSTEM)
    return default() if kind == KIND else None


def active(session: Session, kind: str = KIND) -> Prompt:
    """今使っている予想か動画の版。レース選びは本命と挑戦があるので services/picks.py で選ぶ。"""
    row = session.scalar(select(PromptRow).where(PromptRow.kind == kind, PromptRow.active))
    if row:
        return Prompt(row.id, row.name, row.text)
    if prompt := _fallback(kind):
        return prompt
    raise NoPrompt("予想のプロンプトがありません。プロンプトの画面で取り込んでください")


def get(session: Session, prompt_id: int, kind: str | None = KIND) -> Prompt | None:
    """指定した種類の版。違う種類なら None（レース選びの版を、採点に使わせない）。kind=None は書き出し用。"""
    row = session.get(PromptRow, prompt_id)
    return Prompt(row.id, row.name, row.text) if row and kind in (None, row.kind) else None


def listing(session: Session, kind: str = KIND) -> list[dict]:
    rows = session.scalars(
        select(PromptRow).where(PromptRow.kind == kind).order_by(PromptRow.version, PromptRow.minor)
    ).all()
    mains = _mains(rows)
    using = next((row.id for row in rows if row.active), None)
    items = []
    # 標準のファイルは、DBに版がないときだけ出す（DBが正本。ADR 0009）
    if kind == KIND and not rows and (base := default()):
        items.append(
            {
                "id": None,
                "name": base.name,
                "hash": base.hash,
                "created": None,
                "chars": len(base.text),
                "note": "",
                "kind": KIND,
                "version": None,
                "minor": 0,
                "promotable": False,
                "parent_id": None,
                "reason": "",
                "challenger": False,
            }
        )
    items += [
        {
            "id": r.id,
            "name": r.name,
            "hash": r.hash,
            "created": r.created.isoformat(),
            "chars": len(r.text),
            "note": r.note,
            "kind": r.kind,
            "version": r.version,
            "minor": r.minor,
            "promotable": _promotable(r, mains),
            "parent_id": r.parent_id,
            "reason": r.reason,
            "challenger": r.challenger,
        }
        for r in rows
    ]
    return [{**item, "active": item["id"] == using} for item in items]


def _mains(rows) -> dict[str, int]:
    """メインバージョンの、中身ごとの最後の番号。"""
    return {r.hash: r.version for r in rows if not r.minor}


def _promotable(row: PromptRow, mains: dict[str, int]) -> bool:
    """昇格できる版か。マイナーで、同じ中身のメインバージョンが後にないもの。"""
    return row.minor > 0 and mains.get(row.hash, 0) <= row.version


def can_promote(session: Session, row: PromptRow) -> bool:
    rows = session.scalars(select(PromptRow).where(PromptRow.kind == row.kind).order_by(PromptRow.version))
    return _promotable(row, _mains(rows))


def _insert(
    session: Session,
    name: str,
    text: str,
    note: str,
    parent_id: int | None,
    reason: str,
    kind: str = KIND,
    number: tuple[int, int] | None = None,
) -> PromptRow:
    """number は（メイン, マイナー）の番号。None なら次のメインバージョン。"""
    last = session.scalar(select(func.max(PromptRow.version)).where(PromptRow.kind == kind)) or 0
    version, minor = number or (last + 1, 0)
    row = PromptRow(
        kind=kind,
        version=version,
        minor=minor,
        parent_id=parent_id,
        reason=reason,
        name=name,
        text=text,
        hash=prompts.hash_of(text),
        note=note,
    )
    session.add(row)
    session.flush()
    return row


def add(
    session: Session, name: str, text: str, reason: str = "", parent_id: int | None = None, kind: str = KIND
) -> PromptRow:
    """検査に通ったものだけを保存し、次の予想（動画の版なら、次の動画）から使う。通らなければ ValueError。

    レース選びの版は保存するだけ。本命・挑戦にするかは、利用者が画面で選ぶ（services/picks.choose）。
    """
    if found := problems_of(kind, text):
        raise ValueError(f"このプロンプトは{kind}に使えません：" + "／".join(found))
    row = _insert(session, name, text, "", parent_id, reason, kind)
    if kind != PICK_KIND:
        use(session, row.id, kind)
    return row


def add_draft(
    session: Session,
    name: str,
    text: str,
    note: str,
    parent_id: int | None = None,
    reason: str = "",
    kind: str = KIND,
) -> PromptRow:
    """AIが作ったプロンプト。検査は済んでいる前提で、使うかどうかは利用者が決める。"""
    if found := problems_of(kind, text):
        raise ValueError("／".join(found))
    return _insert(session, name, text, note, parent_id, reason, kind)


NUMBERED = re.compile(r"（v\d+(?:\.\d+)?）(?=(?:\.md)?$)")


def _numbered(name: str, version: int, minor: int = 0) -> str:
    """版の名前の終わりに番号を付ける。前に付けた番号は置き換える（元の名前の「Ver.1.8」などは残す）。"""
    stem = NUMBERED.sub("", name).removesuffix(".md")
    return f"{stem}（v{version}{f'.{minor}' if minor else ''}）.md"


def add_minor(session: Session, base_id: int, text: str, note: str, reason: str) -> PromptRow:
    """利用者の指示で直した版。土台の版のマイナーバージョンにする。使うかどうかは利用者が決める。"""
    base = session.get(PromptRow, base_id)
    if found := problems_of(base.kind, text):
        raise ValueError("／".join(found))
    same = (PromptRow.kind == base.kind, PromptRow.version == base.version)
    minor = session.scalar(select(func.max(PromptRow.minor)).where(*same)) + 1
    name = _numbered(base.name, base.version, minor)
    return _insert(session, name, text, note, base.id, reason, base.kind, (base.version, minor))


def add_main(session: Session, row: PromptRow) -> PromptRow:
    """同じ中身の、次のメインバージョン。保存した版の番号は変えず、新しい版を足す。"""
    last = session.scalar(select(func.max(PromptRow.version)).where(PromptRow.kind == row.kind))
    name = _numbered(row.name, last + 1)
    return _insert(session, name, row.text, "", row.id, f"{row.label} をメインバージョンに昇格", row.kind)


def problems_of(kind: str, text: str) -> list[str]:
    check = {KIND: prompts.problems, PICK_KIND: revise.picking_problems, VIDEO_KIND: script.prompt_problems}
    return check[kind](text)


def keep(session: Session, name: str, text: str, kind: str) -> Prompt:
    """ファイルの版を、DBの版としても残す。同じ中身があれば、それを使う。"""
    hash_ = prompts.hash_of(text)
    row = session.scalar(select(PromptRow).where(PromptRow.kind == kind, PromptRow.hash == hash_).limit(1))
    row = row or _insert(session, name, text, "", None, f"ファイルから取り込み（{name}）", kind)
    return Prompt(row.id, row.name, row.text)


def seed_from_files(session: Session) -> tuple[list[str], list[str]]:
    """`プロンプト/予想/` の `過去版/` と直下の .md を、まだDBにないものだけ取り込む。

    検査に通らないものは取り込まない。何も使っていなければ、直下で最後に取り込んだものを使う。
    返り値は（取り込んだ名前, 取り込まなかった名前と理由）。
    """
    folder = Path(os.getenv("PROMPT_DIR", "/data/prompts"))
    files = sorted((folder / "過去版").glob("*.md")) + sorted(folder.glob("*.md"))
    known = set(session.scalars(select(PromptRow.hash).where(PromptRow.kind == KIND)))
    added, skipped, newest = [], [], None
    for path in files:
        name = path.relative_to(folder).as_posix()
        text = path.read_text("utf-8")
        if prompts.hash_of(text) in known:
            continue
        if found := prompts.problems(text):
            skipped.append(f"{name}：{'／'.join(found)}")
            continue
        row = _insert(session, name, text, "", None, f"ファイルから取り込み（{name}）")
        known.add(row.hash)
        added.append(name)
        if path.parent == folder:
            newest = row
    if newest and not session.scalar(select(PromptRow).where(PromptRow.kind == KIND, PromptRow.active)):
        use(session, newest.id)
    for x in skipped:
        log.info("プロンプトを取り込みませんでした：%s", x)
    return added, skipped


def seed_video(session: Session) -> PromptRow | None:
    """動画の版が1つもなければ、プログラムに書いてある今のプロンプトを初版（v1）として入れ、使う版にする。"""
    if session.scalar(select(PromptRow.id).where(PromptRow.kind == VIDEO_KIND).limit(1)):
        return None
    reason = "初版。これまでプログラムの中に書いてあった台本のプロンプトを、そのまま登録した"
    return add(session, script.SYSTEM_NAME, script.SYSTEM, reason, kind=VIDEO_KIND)


def use(session: Session, prompt_id: int | None, kind: str = KIND) -> None:
    """使う版を切り替える。今の基準で検査し直し、通らなければ ValueError（前の基準で保存した版を使わせない）。"""
    row = session.get(PromptRow, prompt_id) if prompt_id is not None else None
    if row and row.kind != kind:
        raise ValueError(f"{kind}のプロンプトではありません")
    if row and (found := problems_of(kind, row.text)):
        raise ValueError("この版は今の検査に通らないので使えません：" + "／".join(found))
    session.execute(update(PromptRow).where(PromptRow.kind == kind).values(active=False))
    if prompt_id is not None:
        session.execute(update(PromptRow).where(PromptRow.id == prompt_id).values(active=True))


def _by_hash(session: Session, hash_: str, kind: str = KIND) -> Prompt | None:
    """同じ中身の版。DBの版を先に探し、なければ標準のもの。"""
    query = select(PromptRow).where(PromptRow.kind == kind, PromptRow.hash == hash_)
    row = session.scalar(query.order_by(PromptRow.id.desc()).limit(1))
    if row:
        return Prompt(row.id, row.name, row.text)
    base = _fallback(kind)
    return base if base and base.hash == hash_ else None


def pin(session: Session, kind: str, payload: dict) -> dict:
    """依頼するときに使うプロンプトを決めて、仕事に残す。後で切り替えても、この仕事は変わらない。
    波乱度と説明文は、採点に使ったプロンプトがあればそれを使う。"""
    prompt = None
    prediction_id = payload.get("prediction_id")
    if prediction_id is not None and (prediction := session.get(Prediction, prediction_id)):
        if prediction.prompt_id is not None:
            prompt = get(session, prediction.prompt_id)
        prompt = prompt or _by_hash(session, prediction.prompt_hash)
    prompt = prompt or active(session)
    return {"prompt_id": prompt.id, "prompt_hash": prompt.hash}


class PromptChanged(Exception):
    pass


def pinned(session: Session, payload: dict, kind: str = KIND) -> Prompt:
    """仕事に残したプロンプト。中身が変わっていたら、依頼しない（承認した内容と違う依頼をしない）。"""
    if "prompt_hash" not in payload:  # この仕組みより前の仕事
        return active(session, kind)
    if payload["prompt_id"] is None:
        # 標準のファイルで依頼した仕事。DBに取り込み済みなら、同じ中身の版を使う
        prompt = _by_hash(session, payload["prompt_hash"], kind)
    else:
        prompt = get(session, payload["prompt_id"], kind)
    if not prompt or prompt.hash != payload["prompt_hash"]:
        raise PromptChanged("依頼した後で、プロンプトの中身が変わりました。もう一度依頼してください")
    return prompt
