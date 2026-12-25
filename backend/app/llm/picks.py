"""荒れるレースを選ぶ依頼と、回答の検査（ADR 0008）。

採点が済み、オッズが発表された後にだけ使う。人気とオッズを渡すので、採点の依頼（prompts.judge_request）には混ぜない。
判定の基準は、選び方のプロンプト（版）に書く。ここには基準を書かず、回答の形だけを決める。
"""

from pydantic import Field

from app.domain import Race, Run, Runner
from app.llm.prompts import MODEL, AIError, Out, _read
from app.scoring import highpay
from app.scoring.engine import norm_jockey

MAX_PROMPT_CHARS = 30_000


class PickedRace(Out):
    key: str
    score: float = Field(ge=0, le=100)
    picked: bool
    reason: str
    longshots: list[str]


class PickSet(Out):
    races: list[PickedRace]
    summary: str


TASK = """システムの判定基準に従い、<data>の全レースを判定してください。
- 回答の形は、プロンプトの「出力ルールとフォーマット」ではなく、指定の形（JSON）にしてください。
- racesには全レースを1件ずつ入れ、keyはデータのkeyをそのまま使ってください。
- scoreは0〜100の判定スコア。pickedは、狙うレースとして選ぶならtrue。
- reasonは、荒れると見た（または見なかった）根拠を2文以内で。
- longshotsは、注目する穴馬を「馬番 馬名：理由」の形で。いなければ空。
- summaryは、この日の見立てを3文以内で。
- データにないことは推測で埋めず、「未取得」として扱ってください。"""


def _last3f(run: Run, unit: str = "") -> str:
    """上がり3F。走り終えた（着順がある）走りだけに書く。"""
    if run.place_no is None:
        return ""
    return f" 上がり{run.last3f:.1f}{unit}" if run.last3f is not None else " 上がり未取得"


def _run(run: Run | None) -> str:
    if not run:
        return "なし"
    distance = f"{run.distance}m" if run.distance else "距離未取得"
    field = f"/{run.field_size}頭" if run.field_size else ""
    margin = f" {run.margin:+.1f}秒" if run.margin is not None else (" 着差未取得" if run.place_no else "")
    corner = f" 4角{run.corner4}番手" if run.corner4 else ""
    return (
        f"{run.date} {run.venue}{run.surface}{distance} {run.place or '未取得'}着{field}{margin}{corner}"
        f"{_last3f(run, '秒')}"
    )


def _short(run: Run) -> str:
    """3〜5走前を短く書く。場所・日付・4角は省き、条件と着順・着差だけにする。"""
    where = f"{run.surface}{f'{run.distance}m' if run.distance else '距離未取得'}"
    if run.place_no is None:
        return f"{where} {run.place or '着順未取得'}"
    field = f"/{run.field_size}頭" if run.field_size else ""
    margin = f" {run.margin:+.1f}秒" if run.margin is not None else " 着差未取得"
    return f"{where} {run.place}着{field}{margin}{_last3f(run)}"


def _older(r: Runner) -> str:
    return "、".join(_short(x) for x in r.recent[2:5]) or "なし"


def _known(name: str | None) -> bool:
    return bool(name) and name != "未取得"


def _jockey(name: str | None, rate: float | None) -> str:
    if not _known(name):
        return "未取得"
    return f"{name}（{f'{rate:.1f}%' if rate is not None else '勝率は未取得'}）"


def _has_started(r: Runner) -> bool:
    """前走の騎手と日数は、取消・除外を除いた直近の出走から取ってある（build.py）。"""
    return any(x.started for x in r.recent)


def _prev_jockey(r: Runner) -> str:
    if not _known(r.prev_jockey):
        return "未取得" if _has_started(r) else "前走なし"
    if not _known(r.jockey):
        return _jockey(r.prev_jockey, r.prev_jockey_rate)
    if norm_jockey(r.prev_jockey) == norm_jockey(r.jockey):
        return "継続"
    return f"{_jockey(r.prev_jockey, r.prev_jockey_rate)}から乗り替わり"


def _interval(r: Runner) -> str:
    if r.interval_days is None:
        return "未取得" if _has_started(r) else "前走なし"
    return f"{r.interval_days}日"


def _body(body: dict | None, umaban: int) -> str:
    """当日の馬体重。None はオッズと一緒に読んでいない、空や馬がいなければ発表前。"""
    if body is None:
        return "未取得"
    if str(umaban) not in body:
        return "未発表"
    weight, diff = body[str(umaban)]
    if weight is None:
        return "計量できず"
    return f"{weight}kg（{'増減の表示なし' if diff is None else f'{diff:+d}'}）"


def race_text(race: Race, odds: dict[int, float], popularity: dict[int, int], body: dict | None = None) -> str:
    # 出走する全頭（3頭以上）の単勝がそろわないと、見込みは計算できない
    full = len(race.active) >= 3 and {r.umaban for r in race.active} <= set(odds)
    hope = f"{highpay.chance(odds):.0%}" if full else "未取得"
    head = (
        f"## key: {race.key}\n"
        f"{race.venue}{race.number}R {race.name}｜{race.class_name or '未取得'}｜{race.weight_rule}｜"
        f"{race.surface}{race.distance}m {race.direction}｜馬場 {race.going}"
        f"{'（想定）' if race.going_assumed else ''}｜{len(race.active)}頭｜発走 {race.start_time or '未取得'}｜"
        f"10万円以上の見込み {hope}（単勝オッズからの計算）\n"
        "| 馬番 | 馬名 | 性齢 | 調教師 | 斤量(kg) | 当日の馬体重 | 騎手（勝率） | 直近の出走の騎手（勝率） | 直近の出走から | 人気 | 単勝 | 前走 | 前々走 | 3〜5走前 |\n"
        f"|{'---|' * 14}\n"
    )
    rows = []
    for r in sorted(race.active, key=lambda x: x.umaban):
        win = f"{odds[r.umaban]:.1f}" if r.umaban in odds else "未取得"
        pop = popularity.get(r.umaban, "未取得")
        recent = [*r.recent, None, None]
        rows.append(
            f"| {r.umaban} | {r.name} | {r.sex}{r.age} | {r.trainer or '未取得'} | {'未取得' if r.weight is None else f'{r.weight:.1f}'} | {_body(body, r.umaban)} | "
            f"{_jockey(r.jockey, r.jockey_rate)} | {_prev_jockey(r)} | {_interval(r)} | "
            f"{pop} | {win} | {_run(recent[0])} | {_run(recent[1])} | {_older(r)} |"
        )
    return head + "\n".join(rows)


def pick_input(races: list[tuple[Race, dict[int, float]]], bodies: dict[str, dict | None] | None = None) -> str:
    """選ぶ材料。レースの条件と、10万円以上の見込みと、各馬の調教師・斤量・騎手・前走からの日数・人気・単勝オッズ・前5走（上がり3Fを含む）・当日の馬体重（bodies。レースの key ごと）。結果は入れない。"""
    parts = []
    for race, odds in races:
        live = {u: o for u, o in odds.items() if u in {r.umaban for r in race.active}}
        popularity = {u: i for i, (u, _) in enumerate(sorted(live.items(), key=lambda x: (x[1], x[0])), 1)}
        parts.append(race_text(race, live, popularity, (bodies or {}).get(race.key)))
    return "\n\n".join(parts)


def pick_request(system: str, content: str) -> dict:
    return dict(
        model=MODEL,
        effort="high",
        system=system,
        prompt=f"<data>\n{content}\n</data>\n\n{TASK}",
        schema=PickSet.model_json_schema(),
    )


def read_picks(keys: list[str], data) -> PickSet:
    """全レースがそろい、知らないレースがないことを確かめる。"""
    out = _read(PickSet, data)
    got = [x.key for x in out.races]
    if len(got) != len(set(got)) or set(got) != set(keys):
        raise AIError("AIの回答に、レースの抜け・重複・知らないレースがあります")
    return out
