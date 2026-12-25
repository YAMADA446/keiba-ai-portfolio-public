"""答え合わせから、プロンプトを直す材料を作る（ADR 0016）。通信・DB・AIを使わない純粋な関数だけを置く。

数字はここで計算し、AIには読ませるだけにする。個別のレースの記録がプロンプトへ写らないよう、
馬名・日付・レース番号は材料に入れない。採点を直す材料には、人気・オッズ・配当も入れない（ADR 0002）。
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from statistics import mean, median

from app.domain import Race
from app.review.settle import accuracy
from app.scoring.engine import Scored

MARKED = 8  # 印が付くのは8位まで（注を含む）
MISSED_LIMIT = 30  # 大きく外した例の数
RACE_LIMIT = 150  # レース選びの材料に載せるレースの数
NOTE_CHARS = 200
JUDGED = ("馬場", "コース", "距離", "血統")  # AIが採点する項目


@dataclass(frozen=True)
class ScoredRace:
    """採点と結果。人気・オッズ・配当の欄は意図的に持たない。"""

    race: Race
    scored: list[Scored]
    order: list[int]
    version: str  # 採点に使った版の名前と識別
    provider: str
    note: str = ""


@dataclass(frozen=True)
class OddsRace:
    """条件・単勝オッズと結果。レース選びの材料だけに使う。"""

    race: Race
    odds: dict[int, float]
    order: list[int]
    payout: int
    score: float | None = None  # 今の版で選んだときの記録。なければ None
    picked: bool | None = None
    reason: str = ""
    note: str = ""

    @property
    def popularity(self) -> dict[int, int]:
        ranked = sorted(self.odds.items(), key=lambda x: (x[1], x[0]))
        return {umaban: i for i, (umaban, _) in enumerate(ranked, 1)}

    @property
    def favorite(self) -> float | None:
        return min(self.odds.values(), default=None)


def table(headers: list[str], rows: Iterable[list]) -> str:
    def line(cells):
        return "| " + " | ".join(str(c).replace("|", "／").replace("\n", " ") for c in cells) + " |"

    return "\n".join([line(headers), "|" + "---|" * len(headers), *map(line, rows)])


def unnamed(text: str, race: Race) -> str:
    """馬名を伏せる。長い名前から置き換える（短い名前が、長い名前の一部のことがある）。"""
    for name in sorted({r.name for r in race.runners if r.name}, key=len, reverse=True):
        text = text.replace(name, "（馬名）")
    return text


def field_band(race: Race) -> str:
    n = len(race.active)
    return "11頭以下" if n <= 11 else "12〜13頭" if n <= 13 else "14〜15頭" if n <= 15 else "16頭以上"


def distance_band(race: Race) -> str:
    d = race.distance
    return "1400m以下" if d <= 1400 else "1401〜1800m" if d <= 1800 else "1801m以上"


def favorite_band(x: OddsRace) -> str:
    if x.favorite is None:
        return "未取得"
    return "2.4倍以下" if x.favorite < 2.5 else "2.5〜3.4倍" if x.favorite < 3.5 else "3.5倍以上"


def kind_of(race: Race) -> str:
    if race.is_debut:
        return "新馬"
    if race.surface == "障害":
        return "障害"
    return race.grade or race.class_name or "未取得"


def _condition(race: Race) -> str:
    return (
        f"{race.venue} {race.surface}{race.distance}m {kind_of(race)} {race.weight_rule} "
        f"馬場{race.going} {len(race.active)}頭"
    )


def _groups(rows: list, keys: dict[str, Callable]) -> Iterable[tuple[str, str, list]]:
    for label, key in keys.items():
        found: dict[str, list] = {}
        for x in rows:
            found.setdefault(key(x), []).append(x)
        for value in sorted(found):
            yield label, value, found[value]


# --- 予想（採点）を直す材料 ---


def _ranks(x: ScoredRace) -> dict[int, int]:
    return {s.umaban: s.rank for s in x.scored}


def _accuracy(rows: list[ScoredRace]) -> dict:
    return accuracy([{"ranks": _ranks(x), "order": x.order} for x in rows])


def _accuracy_cells(rows: list[ScoredRace]) -> list[str]:
    a = _accuracy(rows)
    return [str(a["races"]), *(f"{a[k]}%" for k in ("honmei_win", "honmei_place", "unmarked"))]


def item_gaps(rows: list[ScoredRace]) -> list[dict]:
    """項目ごとに、3着以内の馬とほかの馬の点の差（レースの中で比べ、レースごとの差を平均する）。"""
    out = []
    labels = list(dict.fromkeys(label for x in rows for s in x.scored for label in s.cells))
    for label in labels:
        gaps, cells = [], []
        for x in rows:
            scores = [(s.umaban in x.order, s.cells[label]) for s in x.scored if label in s.cells]
            good = [c.score for placed, c in scores if placed]
            rest = [c.score for placed, c in scores if not placed]
            cells += [c for _, c in scores]
            if good and rest:
                gaps.append(mean(good) - mean(rest))
        if gaps:
            out.append(
                {
                    "item": label,
                    "races": len(gaps),
                    "gap": round(mean(gaps), 2),
                    "helped": round(sum(g > 0 for g in gaps) / len(gaps) * 100),
                    "estimated": round(sum(c.estimated for c in cells) / len(cells) * 100),
                }
            )
    return out


def _cells(s: Scored, x: ScoredRace) -> str:
    points = "・".join(
        f"{label}{cell.score:g}{'（推定）' if cell.estimated else ''}" for label, cell in s.cells.items()
    )
    return f"{s.rank}位 合計{s.total:g}（{points}）判断：{unnamed(s.reason, x.race)[:NOTE_CHARS] or 'なし'}"


def _missed(rows: list[ScoredRace]) -> list[str]:
    """◎が3着以内に来ず、勝ち馬の評価も低かったレース。勝ち馬の評価が低い順。"""
    found = []
    for x in rows:
        by_rank = {s.rank: s for s in x.scored}
        winner = next((s for s in x.scored if x.order and s.umaban == x.order[0]), None)
        honmei = by_rank.get(1)
        if not winner or not honmei or honmei.umaban in x.order or winner.rank <= 3:
            continue
        found.append(
            (winner.rank, f"- {_condition(x.race)}\n  - ◎：{_cells(honmei, x)}\n  - 勝ち馬：{_cells(winner, x)}")
        )
    found.sort(key=lambda item: -item[0])
    return [text for _, text in found[:MISSED_LIMIT]]


def scoring_material(rows: list[ScoredRace], current: str, bought: str, skip_note: Callable[[str], bool]) -> str:
    """採点を直す材料。bought は「提案どおり買った場合」の的中数、skip_note は材料に入れない反省を見分ける。"""
    headers = ["レース", "◎の1着", "◎の3着以内", "3着以内の無印"]
    versions = list(_groups(rows, {"版": lambda x: f"{x.version} {x.provider}"}))
    parts = [
        f"## 全体（{len(rows)}レース）\n" + table(headers, [_accuracy_cells(rows)]) + f"\n\n{bought}",
        "## 採点に使った版とAIごと\n"
        + table(["版とAI", *headers], [[value, *_accuracy_cells(xs)] for _, value, xs in versions]),
    ]
    if not any(x.version == current for x in rows):
        parts.append(
            f"注意：今の版（{current}）で採点したレースの結果は、まだありません。前の版の結果として読んでください。"
        )
    parts.append(
        "## 項目ごとの効き方\n"
        "差は、3着以内の馬の平均点から、ほかの馬の平均点を引いた値（レースごとに計算して平均）。"
        f"0に近いか負の項目は、着順を分けられていない。あなたが直せるのは{'・'.join(JUDGED)}の採点のしかただけ。\n"
        + table(
            ["項目", "採点", "レース", "差", "差が正のレース", "推定の割合"],
            [
                [
                    g["item"],
                    "AI" if g["item"] in JUDGED else "プログラム",
                    g["races"],
                    f"{g['gap']:+.2f}",
                    f"{g['helped']}%",
                    f"{g['estimated']}%",
                ]
                for g in item_gaps(rows)
            ],
        )
    )
    conditions = {
        "コース": lambda x: x.race.surface,
        "距離": lambda x: distance_band(x.race),
        "頭数": lambda x: field_band(x.race),
        "馬場": lambda x: x.race.going,
        "クラス": lambda x: kind_of(x.race),
    }
    parts.append(
        "## 条件ごと\n"
        + table(
            ["分け方", "条件", *headers],
            [[label, value, *_accuracy_cells(xs)] for label, value, xs in _groups(rows, conditions)],
        )
    )
    if missed := _missed(rows):
        parts.append("## 大きく外した例（◎が4着以下で、勝ち馬の評価が4位以下）\n" + "\n".join(missed))
    if notes := _notes(x for x in rows if not skip_note(x.note)):
        parts.append(notes)
    return "\n\n".join(parts)


def _notes(rows: Iterable[ScoredRace | OddsRace]) -> str:
    lines = [
        f"- {_condition(x.race)}：{unnamed(' '.join(x.note.split()), x.race)[:NOTE_CHARS]}"
        for x in rows
        if x.note.strip()
    ]
    return "## 利用者が書いた反省\n" + "\n".join(lines[:MISSED_LIMIT]) if lines else ""


# --- レース選びを直す材料 ---


def _big_cells(rows: list[OddsRace], target: int) -> list[str]:
    big = sum(x.payout >= target for x in rows)
    return [str(len(rows)), str(big), f"{big / len(rows) * 100:.1f}%", f"{int(median(x.payout for x in rows)):,}円"]


def pick_material(rows: list[OddsRace], target: int) -> str:
    """レース選びを直す材料。rows は新しい順。"""
    headers = ["レース", f"{target:,}円以上", "割合", "配当の中央値"]
    parts = [f"## 全部のレース（物差し）\n{table(headers, [_big_cells(rows, target)])}"]
    judged = [x for x in rows if x.picked is not None]
    if judged:
        groups = _groups(judged, {"判定": lambda x: "選んだ" if x.picked else "選ばなかった"})
        parts.append(
            "## 今の版で判定したレース\n"
            + table(["判定", *headers], [[value, *_big_cells(xs, target)] for _, value, xs in groups])
        )
    else:
        parts.append(
            "注意：今の版で判定して結果が出たレースは、まだありません。今のプロンプトの基準を、下の実績に当てはめて考えてください。"
        )
    conditions = {
        "頭数": lambda x: field_band(x.race),
        "1番人気の単勝": favorite_band,
        "斤量": lambda x: x.race.weight_rule,
        "クラス": lambda x: kind_of(x.race),
        "コース": lambda x: x.race.surface,
        "距離": lambda x: distance_band(x.race),
        "馬場": lambda x: x.race.going,
        "競馬場": lambda x: x.race.venue,
    }
    parts.append(
        "## 条件ごとの荒れやすさ\n"
        + table(
            ["分け方", "条件", *headers],
            [[label, value, *_big_cells(xs, target)] for label, value, xs in _groups(rows, conditions)],
        )
    )
    lines = []
    for x in rows[:RACE_LIMIT]:
        popularity = x.popularity
        lines.append(
            [
                _condition(x.race),
                "未取得" if x.favorite is None else f"{x.favorite:.1f}",
                sum(o <= 10 for o in x.odds.values()),
                "-".join(str(popularity.get(u, "未取得")) for u in x.order),
                f"{x.payout:,}円",
                "記録なし" if x.picked is None else f"{'選んだ' if x.picked else '選ばず'}（{x.score:g}）",
                unnamed(x.reason, x.race)[:NOTE_CHARS] or "—",
            ]
        )
    parts.append(
        "## レースごと（新しい順）\n"
        + table(
            [
                "条件",
                "1番人気の単勝",
                "単勝10倍以下の頭数",
                "1〜3着の人気",
                "3連単の配当",
                "今の版の判定",
                "判定の根拠",
            ],
            lines,
        )
    )
    if notes := _notes(rows):
        parts.append(notes)
    return "\n\n".join(parts)
