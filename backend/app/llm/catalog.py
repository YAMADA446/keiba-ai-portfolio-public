"""予想に使えるAIのモデルの一覧と、おすすめ。

どれも月額プランのログインで使えるものだけを置く（別請求にしない）。
Claude は Claude Code の --model、Gemini は Antigravity CLI の --model（`agy models` の一覧）に渡す。
ChatGPT はモデルを選ばない（既定のモデル）。
"""

from collections.abc import Iterable

from app.llm.prompts import AIError

CLAUDE_DEFAULT = "claude-opus-5-5"

MODELS: dict[str, list[dict]] = {
    "claude": [
        {
            "id": "claude-opus-5-5",
            "name": "Opus 5.5",
            "note": "いちばん賢い。これまでの予想はすべてこのモデル。枠の減りは最も速い",
            "recommended": True,
        },
        {
            "id": "claude-sonnet-5-5",
            "name": "Sonnet 5.5",
            "note": "速さと賢さの釣り合いが良い。枠を節約したい日に",
            "recommended": False,
        },
        {
            "id": "claude-haiku-5-5",
            "name": "Haiku 5.5",
            "note": "いちばん速く、枠の減りも少ない。採点の細かさは落ちるおそれ",
            "recommended": False,
        },
    ],
    # 名前の後ろは考える深さ。2026-12-11 に `agy models` で確かめた一覧
    "gemini": [
        {
            "id": "gemini-4-hydrogen-high",
            "name": "Gemini 4 Hydrogen（High）",
            "note": "じっくり考える。採点の質と時間の釣り合いが良い",
            "recommended": True,
        },
        {
            "id": "gemini-4-hydrogen-xhigh",
            "name": "Gemini 4 Hydrogen（XHigh）",
            "note": "最も深く考える。時間がかかり、枠の減りも多い",
            "recommended": False,
        },
        {
            "id": "gemini-4-hydrogen-medium",
            "name": "Gemini 4 Hydrogen（Medium）",
            "note": "標準。急ぐ日に",
            "recommended": False,
        },
        {
            "id": "gemini-4-hydrogen-low",
            "name": "Gemini 4 Hydrogen（Low）",
            "note": "いちばん速い。採点の細かさは落ちるおそれ",
            "recommended": False,
        },
    ],
}


class UnknownModel(AIError, ValueError):
    """一覧にないモデル。画面にそのまま出せ、入力の検査（pydantic）でも 422 になる。"""


def default(provider: str) -> str | None:
    """選ばなかったときのモデル。Claude は今までと同じ Opus。ほかは各CLIの既定に任せる。"""
    return CLAUDE_DEFAULT if provider == "claude" else None


def check(provider: str, model: str | None) -> str | None:
    """選んだモデルを確かめる。None なら既定。"""
    if model is None:
        return default(provider)
    if model not in {m["id"] for m in MODELS.get(provider, [])}:
        raise UnknownModel("このAIでは選べないモデルです")
    return model


def name_of(provider: str, model: str | None) -> str:
    """画面に出すモデルの名前。一覧にないモデルは、届いた名前のまま出す。"""
    return next((m["name"] for m in MODELS.get(provider, []) if m["id"] == model), model or "")


def model_of(provider: str, usage: dict, served_by: str) -> str | None:
    """保存した採点がどのモデルか。選べるようになる前の採点は、届いたモデル名で見分ける。"""
    ids = {m["id"] for m in MODELS.get(provider, [])}
    # 一覧から外したモデルや壊れた値は使わない
    model = usage.get("requested_model") or served_by
    return model if model in ids else None


def usage_by_model(rows: Iterable[tuple[str, str, dict]]) -> dict[tuple[str, str], dict]:
    """1レースの採点あたりのトークン（実績の平均）。rows は (provider, model, usage)。"""
    sums: dict[tuple[str, str], list[int]] = {}
    for provider, served_by, usage in rows:
        model = model_of(provider, usage or {}, served_by)
        if not model:
            continue
        reads = [usage.get(k) or 0 for k in ("input", "cache_read", "cache_write", "output")]
        s = sums.setdefault((provider, model), [0, 0, 0])
        s[0] += 1
        s[1] += sum(reads[:3])
        s[2] += reads[3]
    return {
        key: {"count": n, "input": i // n, "output": o // n, "total": (i + o) // n} for key, (n, i, o) in sums.items()
    }


def listing(usage: dict[tuple[str, str], dict]) -> dict:
    empty = {"count": 0, "input": 0, "output": 0, "total": 0}
    return {
        provider: {
            "recommended": next(m["id"] for m in models if m["recommended"]),
            "models": [{**m, "usage": usage.get((provider, m["id"]), empty)} for m in models],
        }
        for provider, models in MODELS.items()
    }
