"""Race を「全出馬表収集プロンプト.md」の形のMarkdownにする。取り込みは markdown_parser.py。"""

import re

from app.collector.build import fmt
from app.domain import Race, Run

N = "未取得"


def _margin(x: Run) -> str:
    if x.place == "1":
        return f"0.0秒（2着との差：{f'-{x.runner_up_gap:.1f}秒' if x.runner_up_gap is not None else N}）"
    return f"+{x.margin:.1f}秒" if x.margin is not None else N


def _run(x: Run) -> str:
    size = f"{x.field_size or N}頭・{x.umaban or N}番（馬番）"
    return "／".join(
        [
            x.date,
            f"{x.venue}・{x.surface}{x.distance or N}m・{x.going or N}",
            f"{x.race_name}・{x.grade or x.class_name or '格なし'}",
            size,
            f"{x.place}着" if x.place.isdigit() else x.place or N,
            _margin(x),
            f"{x.corner4}番手" if x.corner4 else N,
            x.jockey or N,
        ]
    )


def _pct(v: float | None) -> str:
    return N if v is None else f"{v:.1f}%"


def render(race: Race) -> str:
    lines = [
        "## 1. レース基本情報",
        f"- レース名：{race.name}",
        f"- 開催日・競馬場・レース番号：{race.date} {race.venue} {race.number}R",
        f"- 開催日数（開催何日目か）：{race.meeting_no}回{race.venue}{race.meeting_day}日目",
        f"- コース・距離・回り：{race.surface}{race.distance}m・{race.direction + ('回り' if race.direction in ('左', '右') else '') or N}",
        f"- クラス・格：{race.class_name or N}／{race.grade or '格なし'}",
        f"- 斤量規定：{race.weight_rule}",
        f"- 想定・発表馬場状態：{race.going}（{'想定' if race.going_assumed else '発表'}）",
        f"- 出走頭数：{len(race.runners)}頭",
        "",
        "## 2. 出走馬別データ（馬番順・全頭分）",
    ]
    missing = []
    for r in sorted(race.runners, key=lambda r: r.umaban):
        gap = "前走なし" if r.interval_days is None else f"{r.interval_days}日"
        diff = "" if r.prev_body_diff is None else f"（{r.prev_body_diff:+d}kg）"
        bw = f"{r.prev_body_weight}kg{diff}" if r.prev_body_weight else N
        if r.prev_jockey is None:
            pj = "前走なし"
        elif r.prev_jockey.replace(" ", "") == re.sub(r"[▲△☆◇★\s]", "", r.jockey):
            pj = f"{r.prev_jockey}／継続"
        else:
            pj = f"{r.prev_jockey}／乗り替わり／{_pct(r.prev_jockey_rate)}"
        wins = N if r.jockey_graded_wins is None else f"{r.jockey_graded_wins}勝"
        lines += [
            "",
            f"### 【{r.umaban}】{r.name}（枠番：{r.waku or N}枠）{'【取消】' if r.cancelled else ''}",
            f"- **基本属性**: {r.sex}／{r.age}歳／{r.weight if r.weight is not None else N}kg",
            f"- **休養・馬体重**: {gap}／{bw}",
            f"- **血統**: 父：{r.sire} ／ 母父：{r.damsire}",
            f"- **今回騎手**: {r.jockey} ／ {_pct(r.jockey_rate)} ／ {wins}",
            f"- **前走騎手**: {pj}",
            "- **条件別通算成績（着度数：1着-2着-3着-着外）**:",
            f"  - 今回の馬場状態（{race.surface}・{race.going}）での実績：{fmt(r.going_record)}",
            f"  - 同競馬場・同回りでの実績：{fmt(r.course_record)}",
            f"  - 今回距離（{race.surface}{race.distance}m）での実績：{fmt(r.distance_record)}"
            + (f"※{r.neighbor_note}" if r.neighbor_note else ""),
            "- **格実績（重賞・OP・Lでの好走歴）**:",
        ]
        lines += [f"  - {_run(x)}" for x in r.grade_runs] or ["  - " + ("なし" if r.grade_complete else N)]
        if r.grade_runs and not r.grade_complete:
            lines.append("  - ほかに未取得あり")
        lines.append("- **過去5走成績**（新しい順）:")
        for i in range(5):
            lines.append(f"  - {i + 1}走前：{_run(r.recent[i]) if i < len(r.recent) else 'なし'}")
        for label, v in [("騎手勝率", r.jockey_rate), ("通算成績", r.distance_record)]:
            if v is None:
                missing.append(f"{r.name}: {label}")
        if not r.grade_complete:
            missing.append(f"{r.name}: 格実績の一部")
    lines += [
        "",
        "## 未取得・要確認項目",
        *([f"- {x}" for x in missing + race.notes] or ["- なし"]),
        f"- 出典: {race.source_url or '手入力'}",
    ]
    return "\n".join(lines) + "\n"
