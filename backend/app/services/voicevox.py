"""VOICEVOX（ずんだもんの声）を、画面から起動・停止する（ADR 0011）。

入れ物の中から Docker は動かさない（Docker を操れる権限を入れ物に渡さないため）。
画面で押すと頼みごとを1つ残し、Mac 上の橋渡し（bridge/）が次の合図のときに受け取って、
決まった2つのコマンド（起動・停止）のどちらかだけを動かす。頼みごとは一度に1つだけ。
"""

import time
from dataclasses import dataclass, field

import httpx

from app.video import render

ACTIONS = {"start": "起動", "stop": "停止"}
PENDING_SECONDS = 60  # 橋渡しが受け取らないまま、この時間を過ぎた頼みごとは捨てる（後から古い頼みが動かないように）
WORKING_SECONDS = 15 * 60  # 結果が届かないまま、この時間を過ぎたら終わったものとみなす（橋渡しの上限と同じ）


class Busy(RuntimeError):
    """前の頼みごとが終わっていない。"""


@dataclass
class VoicevoxState:
    pending: tuple[str, float] | None = None  # 橋渡しにまだ渡していない頼みごとと、頼んだ時刻
    working: tuple[str, float] | None = None  # 橋渡しが動かしている頼みごとと、渡した時刻
    last: dict = field(default_factory=dict)  # 最後の結果 {action, ok, message, at}


state = VoicevoxState()


def _expire(now: float) -> None:
    if state.pending and now - state.pending[1] > PENDING_SECONDS:
        state.pending = None
    if state.working and now - state.working[1] > WORKING_SECONDS:
        state.working = None


def version(timeout: float = 2.0) -> str | None:
    """動いていれば版を返す。止まっていれば None。"""
    try:
        reply = httpx.get(f"{render.voicevox_url()}/version", timeout=timeout)
        reply.raise_for_status()
        return reply.text.strip().strip('"')
    except httpx.HTTPError:
        return None


def ask(action: str, now: float | None = None) -> None:
    if action not in ACTIONS:
        raise ValueError(action)
    now = time.time() if now is None else now
    _expire(now)
    busy = state.pending or state.working
    if busy:
        raise Busy(f"VOICEVOX の{ACTIONS[busy[0]]}を待っています。終わってから押してください")
    state.pending = (action, now)


def take(now: float | None = None) -> str | None:
    """橋渡しが、頼みごとを1つ受け取る。"""
    now = time.time() if now is None else now
    _expire(now)
    if not state.pending:
        return None
    action, state.pending = state.pending[0], None
    state.working = (action, now)
    return action


def report(action: str, ok: bool, message: str) -> None:
    state.working = None
    state.last = {"action": action, "ok": ok, "message": message[:500], "at": time.time()}


def status(bridge_alive: bool, now: float | None = None) -> dict:
    _expire(time.time() if now is None else now)
    found = version()
    busy = state.pending or state.working
    return dict(
        running=found is not None,
        version=found or "",
        bridge=bridge_alive,
        busy=ACTIONS[busy[0]] if busy else "",
        last=state.last,
    )
