"""荒れるレースを選ぶ仕事と、その記録（ADR 0008）。

選び方は版で持ち、結果を見て入れ替える仮説として扱う。画面で選んだDBの版を先に使い、
なければ `プロンプト/レース選び/` のファイルを使う（ADR 0016）。
採点が済み、オッズが発表されたレースだけを材料にする。選んだ結果で、採点・印・買い目は変えない。
"""

import os
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain import Race
from app.llm import picks as llm_picks
from app.llm import prompts
from app.models import Job, OddsRow, PickRow, PromptRow, RaceRow, ResultRow
from app.services import predictions, prompt_store

TARGET = 100_000  # 狙う配当（3連単、100円あたり）。選び方の基準ではなく、比べるときの物差し


class NotReady(Exception):
    """画面にそのまま出せる、選べない理由。"""


@dataclass(frozen=True)
class PickPrompt:
    name: str
    text: str
    id: int | None = None  # DBの版。None はファイル

    @property
    def hash(self) -> str:
        return prompts.hash_of(self.text)


ROLES = ("本命", "挑戦")


def _read(folder: Path, where: str) -> PickPrompt | None:
    """フォルダの直下の .md を1つ読む。なければ None。2つ以上や、使えない中身なら NotReady。"""
    files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    if not files:
        return None
    if len(files) > 1:
        raise NotReady(f"{where}に .md が{len(files)}つあります。1つだけ残し、前の版は 過去版/ へ移してください")
    text = files[0].read_text("utf-8")
    if not text.strip():
        raise NotReady(f"{where}の選び方のプロンプトが空です")
    if len(text) > llm_picks.MAX_PROMPT_CHARS:
        raise NotReady(f"{where}の選び方のプロンプトが長すぎます（{llm_picks.MAX_PROMPT_CHARS:,}文字まで）")
    if text.lstrip().startswith("-"):
        raise NotReady(f"{where}の選び方のプロンプトの先頭を「-」にしないでください")
    return PickPrompt(files[0].name, text)


def _folder() -> Path:
    return Path(os.getenv("PICK_DIR", "/data/picks"))


def _flag(role: str):
    return PromptRow.active if role == "本命" else PromptRow.challenger


def _chosen(session: Session, role: str) -> PickPrompt | None:
    """画面で選んだDBの版。"""
    row = session.scalar(select(PromptRow).where(PromptRow.kind == prompt_store.PICK_KIND, _flag(role)))
    return PickPrompt(row.name, row.text, row.id) if row else None


def choose(session: Session, role: str, prompt_id: int | None) -> None:
    """本命か挑戦にする版を決める。None なら外す（ファイルがあれば、それに戻る）。"""
    row = session.get(PromptRow, prompt_id) if prompt_id is not None else None
    if prompt_id is not None and (not row or row.kind != prompt_store.PICK_KIND):
        raise LookupError("レース選びの版ではありません")
    if row and (found := prompt_store.problems_of(row.kind, row.text)):
        raise ValueError("この版は使えません：" + "／".join(found))
    key = _flag(role).key
    session.execute(update(PromptRow).where(PromptRow.kind == prompt_store.PICK_KIND).values({key: False}))
    if row:
        # 1つの版が、本命と挑戦を兼ねることはない
        session.execute(
            update(PromptRow).where(PromptRow.id == row.id).values({"active": False, "challenger": False, key: True})
        )


def stored_current(session: Session) -> prompt_store.Prompt:
    """今の版（本命）を、DBの版として返す。ファイルなら、直す前の版として残す。"""
    prompt = current_prompt(session)
    if prompt.id is not None:  # 昇格した版と元の版は中身が同じなので、中身では探さない
        return prompt_store.Prompt(prompt.id, prompt.name, prompt.text)
    return prompt_store.keep(session, prompt.name, prompt.text, prompt_store.PICK_KIND)


def current_prompt(session: Session) -> PickPrompt:
    """今の版（本命）。画面で選んだ版か、`レース選び/` の直下にある1つの .md（過去版/・挑戦/ の中は使わない）。"""
    if chosen := _chosen(session, "本命"):
        return chosen
    prompt = _read(_folder(), "プロンプト/レース選び/ の直下")
    if prompt is None:
        raise NotReady("選び方のプロンプト（プロンプト/レース選び/ の直下の .md）がありません")
    return prompt


def challenger_prompt(session: Session) -> PickPrompt | None:
    """試す版（挑戦）。画面で選んだ版か、`レース選び/挑戦/` の直下の .md。なければ None（本命だけで選ぶ）。"""
    prompt = _chosen(session, "挑戦") or _read(_folder() / "挑戦", "プロンプト/レース選び/挑戦/ ")
    if prompt and prompt.hash == current_prompt(session).hash:
        raise NotReady("挑戦の版が、今の版と同じ中身です。比べるには中身を変えてください")
    return prompt


def prompt_for(session: Session, role: str) -> PickPrompt | None:
    return current_prompt(session) if role == "本命" else challenger_prompt(session)


def candidates(session: Session, date: str, provider: str) -> list[tuple[RaceRow, Race, dict[int, float]]]:
    """材料にするレース。採点が済み、オッズが読めているものだけ。結果は使わない。"""
    out = []
    for row in session.scalars(select(RaceRow).where(RaceRow.date == date).order_by(RaceRow.key)):
        odds_row = session.get(OddsRow, row.id)
        if not odds_row or not odds_row.win or not predictions.latest(session, row.id, provider):
            continue
        race = Race(**row.data)
        cancelled = {int(u) for u in odds_row.cancelled or []}
        for runner in race.runners:
            runner.cancelled = runner.cancelled or runner.umaban in cancelled
        out.append((row, race, {int(u): float(o) for u, o in odds_row.win.items()}))
    return out


def payloads(session: Session, date: str, provider: str) -> list[dict]:
    """仕事に残す内容。挑戦の版があれば、同じ日・同じレースで2つ選ばせる（ADR 0010）。選べないときは NotReady。"""
    versions = [("本命", current_prompt(session))]
    if challenger := challenger_prompt(session):
        versions.append(("挑戦", challenger))
    if not candidates(session, date, provider):
        raise NotReady("採点が済み、オッズが発表されたレースがありません。予想とオッズの取得を先に行ってください")
    return [
        {"date": date, "provider": provider, "role": role, "prompt_name": p.name, "prompt_hash": p.hash}
        for role, p in versions
    ]


def build_request(session: Session, job: Job) -> tuple[dict, dict]:
    try:
        prompt = prompt_for(session, job.payload.get("role", "本命"))
    except NotReady as error:
        raise prompts.AIError(str(error)) from error
    if not prompt or prompt.hash != job.payload["prompt_hash"]:
        raise prompts.AIError("依頼した後で、選び方のプロンプトが変わりました。もう一度依頼してください")
    rows = candidates(session, job.payload["date"], job.payload.get("provider", "claude"))
    if not rows:
        raise prompts.AIError("材料にできるレースがありません")
    bodies = {race.key: session.get(OddsRow, row.id).body for row, race, _ in rows}
    content = llm_picks.pick_input([(race, odds) for _, race, odds in rows], bodies)
    snapshot = {"races": [[row.id, race.key] for row, race, _ in rows], "input": content}
    return llm_picks.pick_request(prompt.text, content), snapshot


def accept(session: Session, job: Job, data, usage: dict) -> None:
    snapshot = job.payload["snapshot"]
    ids = {key: race_id for race_id, key in snapshot["races"]}
    out = llm_picks.read_picks(list(ids), data)
    items = [{"race_id": ids[x.key], **x.model_dump()} for x in out.races]
    session.add(
        PickRow(
            date=job.payload["date"],
            provider=job.payload.get("provider", "claude"),
            prompt_name=job.payload["prompt_name"],
            prompt_hash=job.payload["prompt_hash"],
            role=job.payload.get("role", "本命"),
            model=usage.get("served_by", ""),
            items=sorted(items, key=lambda x: -x["score"]),
            summary=out.summary,
            input_text=snapshot["input"],
            usage=usage,
        )
    )
    # 材料の全文は記録に残したので、仕事の側からは消す（処理の一覧を重くしない）
    job.payload = {**job.payload, "snapshot": {"races": snapshot["races"]}}


def _trifecta(session: Session, race_id: int) -> int | None:
    result = session.get(ResultRow, race_id)
    return result.outcome.get("trifecta_payout") if result else None


def listing(session: Session, date: str) -> list[dict]:
    rows = session.scalars(select(PickRow).where(PickRow.date == date).order_by(PickRow.id.desc()))
    return [
        {
            "id": row.id,
            "date": row.date,
            "provider": row.provider,
            "prompt_name": row.prompt_name,
            "prompt_hash": row.prompt_hash,
            "role": row.role,
            "summary": row.summary,
            "created": row.created.isoformat(),
            "items": [{**x, "trifecta": _trifecta(session, x["race_id"])} for x in row.items],
        }
        for row in rows
    ]


def _bucket(payouts: list[int | None]) -> dict:
    known = [p for p in payouts if p is not None]
    big = sum(p >= TARGET for p in known)
    return {
        "races": len(payouts),
        "settled": len(known),
        "big": big,
        "rate": round(big / len(known) * 100, 1) if known else None,
        "median": int(median(known)) if known else None,
    }


def stats(session: Session) -> list[dict]:
    """版ごとに、選んだレースと選ばなかったレースの結果を比べる。同じ日を選び直したときは、最後の記録だけを数える。"""
    latest: dict[tuple[str, str, str], PickRow] = {}
    for row in session.scalars(select(PickRow).order_by(PickRow.id)):
        latest[(row.prompt_name, row.prompt_hash, row.date)] = row
    versions: dict[tuple[str, str], dict] = {}
    for (name, hash_, date), row in latest.items():
        v = versions.setdefault((name, hash_), {"name": name, "hash": hash_, "dates": [], "picked": [], "others": []})
        v["dates"].append(date)
        for x in row.items:
            v["picked" if x["picked"] else "others"].append(_trifecta(session, x["race_id"]))
    return [
        {
            "name": v["name"],
            "hash": v["hash"],
            "days": len(v["dates"]),
            "picked": _bucket(v["picked"]),
            "others": _bucket(v["others"]),
        }
        for v in versions.values()
    ]


def compare(session: Session) -> list[dict]:
    """同じ日に使った2つの版を、同じレースで比べる（ADR 0010）。

    日ごと・AIごと・版ごとに最後の記録を使う。2つの版が同じ日に同じAIで選んだときだけを数え、
    レースを「両方選んだ／a だけ／b だけ／どちらも選ばない」に分ける。a は先に使い始めた版。
    """
    latest: dict[tuple[str, str], dict[tuple[str, str], PickRow]] = {}
    first: dict[tuple[str, str], int] = {}
    for row in session.scalars(select(PickRow).order_by(PickRow.id)):
        version = (row.prompt_name, row.prompt_hash)
        first.setdefault(version, row.id)
        latest.setdefault(version, {})[(row.date, row.provider)] = row
    out = []
    order = sorted(latest, key=first.__getitem__)
    for i, a in enumerate(order):
        for b in order[i + 1 :]:
            days = sorted(set(latest[a]) & set(latest[b]))
            if not days:
                continue
            groups: dict[str, list[int | None]] = {k: [] for k in ("both", "a_only", "b_only", "neither", "all")}
            for day in days:
                pa = {x["race_id"]: x["picked"] for x in latest[a][day].items}
                pb = {x["race_id"]: x["picked"] for x in latest[b][day].items}
                for race_id in sorted(set(pa) & set(pb)):
                    payout = _trifecta(session, race_id)
                    key = {(True, True): "both", (True, False): "a_only", (False, True): "b_only"}.get(
                        (pa[race_id], pb[race_id]), "neither"
                    )
                    groups[key].append(payout)
                    groups["all"].append(payout)
            out.append(
                {
                    "a": {"name": a[0], "hash": a[1]},
                    "b": {"name": b[0], "hash": b[1]},
                    "days": len({date for date, _ in days}),
                    "groups": {k: _bucket(v) for k, v in groups.items()},
                }
            )
    return out
