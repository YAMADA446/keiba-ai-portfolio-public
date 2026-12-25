"""予想と動画の台本に使うプロンプトの取り込み・書き出し・切り替え。検査は prompt_store.problems_of。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.api.deps import Db, Provider, markdown_file
from app.llm import prompts
from app.services import ai_queue, prompt_edits, prompt_store

router = APIRouter(prefix="/api/prompts")


# この画面で取り込み、使う版を選べる種類。レース選びの版は、本命と挑戦を api/picks.py で選ぶ
Kind = Literal["予想", "レース選び", "動画"]  # 取り込めるもの
Using = Literal["予想", "動画"]  # 使う版を1つ選ぶもの。レース選びの本命・挑戦は /api/picks/prompt で選ぶ


class PromptIn(BaseModel):
    kind: Kind = "予想"
    name: str = Field(min_length=1, max_length=200)
    # 長すぎるものは problems で説明するため、ここでは少し多めに受け取る
    text: str = Field(max_length=prompts.MAX_CHARS * 2)


class NewVersion(PromptIn):
    reason: str = Field(default="", max_length=2000)  # この版を作った理由
    parent_id: int | None = None  # 元にした版


class Material(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=prompts.MERGE_MAX_CHARS)


class MergeIn(BaseModel):
    provider: Provider = "claude"
    materials: list[Material] = Field(min_length=1, max_length=prompts.MERGE_MAX_FILES)


class UseIn(BaseModel):
    kind: Using = "予想"
    id: int | None


@router.get("")
def list_prompts(session: Db, kind: Literal["予想", "レース選び", "動画"] = "予想"):
    return prompt_store.listing(session, kind)


@router.post("/check")
def check(body: PromptIn):
    """保存せずに、その種類（予想・レース選び・動画の台本）に使えるかだけを調べる。"""
    found = prompt_store.problems_of(body.kind, body.text)
    return {"problems": found, "hash": prompts.hash_of(body.text), "chars": len(body.text)}


@router.post("")
def import_prompt(body: NewVersion, session: Db):
    if body.parent_id is not None and not prompt_store.get(session, body.parent_id, body.kind):
        raise HTTPException(404, "元にする版がありません")
    try:
        row = prompt_store.add(session, body.name, body.text, body.reason, body.parent_id, body.kind)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"id": row.id, "hash": row.hash, "version": row.version}


@router.post("/merge")
def merge(body: MergeIn, session: Db):
    """取り込んだ資料と今のプロンプトを、AIにまとめさせる。結果は下書きとして残り、勝手には使わない。"""
    if sum(len(m.text) for m in body.materials) > prompts.MERGE_MAX_CHARS:
        raise HTTPException(422, f"資料が長すぎます（合計{prompts.MERGE_MAX_CHARS:,}文字まで）")
    if reason := ai_queue.problem(body.provider):
        raise HTTPException(409, reason)
    payload = {"provider": body.provider, "materials": [m.model_dump() for m in body.materials]}
    return {"job": ai_queue.enqueue(session, "merge", payload).id}


@router.put("/active")
def use_prompt(body: UseIn, session: Db):
    if body.id is not None and not prompt_store.get(session, body.id, body.kind):
        raise HTTPException(404, "そのプロンプトはありません")
    try:
        prompt_store.use(session, body.id, body.kind)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}


@router.post("/{prompt_id}/promote")
def promote(prompt_id: int, session: Db):
    """マイナーバージョンを、次のメインバージョンにして使う（ADR 0019）。"""
    try:
        row = prompt_edits.promote(session, prompt_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except prompt_edits.NotReady as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"id": row.id, "label": row.label}


# 下の3つは順番を変えない。「active.md」などを番号として読まないように先に置く
@router.get("/active.md", response_class=PlainTextResponse)
def export_active(session: Db):
    prompt = prompt_store.active(session)
    return markdown_file(prompt.text, prompt.name)


@router.get("/default.md", response_class=PlainTextResponse)
def export_default():
    if not (prompt := prompt_store.default()):
        raise HTTPException(404, "標準のファイルがありません")
    return markdown_file(prompt.text, prompt.name)


@router.get("/{prompt_id}.md", response_class=PlainTextResponse)
def export_prompt(prompt_id: int, session: Db):
    if not (prompt := prompt_store.get(session, prompt_id, kind=None)):
        raise HTTPException(404, "そのプロンプトはありません")
    return markdown_file(prompt.text, prompt.name)
