"""「全出馬表収集プロンプト.md」の形のMarkdownを検査し、Race に変換する。"""

import re

from app.collector.markdown import N
from app.domain import Race, Record, Run, Runner

HEADINGS = ("## 1. レース基本情報", "## 2. 出走馬別データ", "## 未取得・要確認項目")
RACE_KEY = re.compile(
    r"(\d{4})[-年/](\d{1,2})[-月/](\d{1,2})日?[^\n]*?"
    r"(札幌|函館|福島|新潟|東京|中山|中京|京都|阪神|小倉)[^\d\n]*(\d+)\s*R"
)
GRADES = (
    ("GIII", re.compile(r"GIII|GⅢ|G3")),
    ("GII", re.compile(r"GII|GⅡ|G2")),
    ("GI", re.compile(r"GI|GⅠ|G1")),
    ("L", re.compile(r"(^|[・／])L$|リステッド")),
    ("OP", re.compile(r"(^|[・／])OP$|オープン")),
)


def validate(text: str) -> list[str]:
    """問題点の一覧。空なら合格。"""
    errors = [f"見出しがありません: {heading}" for heading in HEADINGS if heading not in text]
    if re.search(r"単勝オッズ|番人気|単勝人気", text):
        errors.append("人気・オッズが混ざっています（別の欄に入力してください）")
    numbers = re.findall(r"^### 【(\d+)】", text, re.M)
    if len(numbers) != len(set(numbers)):
        errors.append("馬番が重複しています")
    declared = re.search(r"出走頭数：\s*(\d+)", text)
    if not declared or not numbers or int(declared[1]) != len(numbers):
        errors.append(f"出走頭数（{declared[1] if declared else '不明'}）と馬の数（{len(numbers)}）が合いません")
    if re.search(r"[着／]\s*[^／\n]*馬身", text):
        errors.append("着差に馬身表記があります")
    return errors


def parse(text: str) -> Race:
    if errors := validate(text):
        raise ValueError(" / ".join(errors))
    head, body = text.split(HEADINGS[1], 1)
    body = body.split(HEADINGS[2])[0]
    key = RACE_KEY.search(_header(head, "開催日・競馬場"))
    course = re.search(r"(障害|ダート|芝)\s*([\d,]+)m?(?:・(右|左|直線))?", _header(head, "コース・距離"))
    if not key or not course:
        raise ValueError("開催日・競馬場・レース番号、またはコースを読めません")
    meeting = re.search(r"(\d+)回\D+?(\d+)日", _header(head, "開催日数"))
    class_name, going = _header(head, "クラス・格"), _header(head, "想定・発表馬場状態")
    going_match = re.search(r"稍重|不良|良|重", going)
    return Race(
        name=_header(head, "レース名"),
        date=f"{key[1]}-{int(key[2]):02}-{int(key[3]):02}",
        venue=key[4],
        number=int(key[5]),
        meeting_no=int(meeting[1]) if meeting else None,
        meeting_day=int(meeting[2]) if meeting else None,
        surface=course[1],
        distance=int(course[2].replace(",", "")),
        direction=course[3] or "",
        class_name=class_name.split("／")[0],
        grade=_grade(class_name),
        weight_rule=_header(head, "斤量規定") or N,
        going=going_match[0] if going_match else "良",
        going_assumed="発表" not in going,
        runners=[_runner(block) for block in re.split(r"^### ", body, flags=re.M)[1:]],
    )


def _header(head: str, label: str) -> str:
    m = re.search(rf"^- {label}[^：\n]*：\s*(.+)$", head, re.M)
    return m[1].strip() if m else ""


def _field(block: str, label: str) -> str:
    m = re.search(rf"\*\*{label}[^*]*\*\*[^:：\n]*[:：]\s*(.*)$", block, re.M)
    return m[1].strip() if m else ""


def _grade(text: str) -> str:
    return next((grade for grade, pattern in GRADES if pattern.search(text)), "")


def _int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text)
    return int(m[1]) if m else None


def _percent(parts: list[str]) -> float | None:
    matches = (re.search(r"([\d.]+)%", part) for part in parts)
    return next((float(m[1]) for m in matches if m), None)


def _record(block: str, label: str) -> Record | None:
    """通算成績。「未取得」は None、出走なしは0戦として区別する。"""
    line = re.search(rf"{label}[^\n]*?実績[：:](.*)$", block, re.M)
    text = line[1] if line else ""
    if m := re.search(r"\d+戦\s*[（(](\d+)-(\d+)-(\d+)-(\d+)", text):
        return Record(first=int(m[1]), second=int(m[2]), third=int(m[3]), other=int(m[4]))
    return Record() if re.search(r"(?<!\d)0戦", text) else None


def _interval_days(text: str) -> int | None:
    if (days := _int(r"(\d+)日", text)) is not None:
        return days
    if (weeks := _int(r"中(\d+)週", text)) is not None:
        return (weeks + 1) * 7
    months = _int(r"約(\d+)[かヶカ]月", text)
    return months * 30 if months is not None else None


def _runs(lines: list[str]) -> list[Run]:
    return [run for run in map(_run, lines) if run]


def _run(text: str) -> Run | None:
    parts = [part.strip() for part in text.split("／")]
    if len(parts) < 8:
        return None
    day, course, race, size, place_text, margin_text, corner, jockey = parts[:8]
    d = re.search(r"(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})", day)
    c = re.match(r"(.+?)・?(障害|ダート|ダ|芝)\s*(\d+)m?(?:・(.+))?$", course)
    if not d or not c:
        return None
    grade = _grade(race)
    place_match = re.match(r"(\d+)着", place_text)
    place = place_match[1] if place_match else place_text
    seconds = re.search(r"([+-]?\d+\.\d)秒", margin_text)
    gap = re.search(r"2着との差：-?(\d+\.\d)", margin_text)
    margin = abs(float(seconds[1])) if seconds else None
    return Run(
        date=f"{d[1]}-{int(d[2]):02}-{int(d[3]):02}",
        venue=c[1].strip("・"),
        surface="ダート" if c[2] == "ダ" else c[2],
        distance=int(c[3]),
        going=(c[4] or "").replace(N, ""),
        race_name=race.split("・")[0],
        grade=grade,
        class_name="" if grade else race.split("・")[-1],
        field_size=_int(r"(\d+)頭", size),
        umaban=_int(r"(\d+)番（馬番）", size),
        place=place,
        margin=0.0 if place == "1" else margin,
        runner_up_gap=float(gap[1]) if gap else None,
        corner4=_int(r"(\d+)番手", corner),
        jockey=jockey.replace(N, ""),
    )


def _runner(block: str) -> Runner:
    title = re.match(r"【(\d+)】(.+?)（枠番：\s*(\S+?)枠?）(.*)", block)
    if not title:
        raise ValueError(f"馬の見出しを読めません: {block[:30]}")
    basic = re.search(r"(牡|牝|セン|せん)\s*／\s*(\d+)歳\s*／\s*([\d.]+)?", _field(block, "基本属性"))
    if not basic:
        raise ValueError(f"{title[2]}の基本属性を読めません")
    rest = _field(block, "休養・馬体重")
    body_weight = re.search(r"(\d{3})kg(?:（([+-]\d+)kg）)?", rest)
    pedigree = re.search(r"父：\s*(.+?)\s*／\s*母父：\s*(.+)$", _field(block, "血統"))
    jockey = [part.strip() for part in _field(block, "今回騎手").split("／")]
    previous = [part.strip() for part in _field(block, "前走騎手").split("／")]
    has_previous = bool(previous[0]) and "前走なし" not in previous[0]
    grade_match = re.search(r"\*\*格実績.*?\n(.*?)- \*\*過去5走", block, re.S)
    grade_text = grade_match[1] if grade_match else ""
    grade_heads = re.sub(r"／[^\n]*", "", grade_text)
    return Runner(
        umaban=int(title[1]),
        waku=int(title[3]) if title[3].isdigit() else None,
        name=title[2],
        sex="セン" if basic[1] == "せん" else basic[1],
        age=int(basic[2]),
        weight=float(basic[3]) if basic[3] else None,
        sire=pedigree[1] if pedigree else N,
        damsire=pedigree[2] if pedigree else N,
        jockey=jockey[0] or N,
        jockey_rate=_percent(jockey[1:]),
        jockey_graded_wins=_int(r"(\d+)勝", " ".join(re.sub(r"[\d.]+%", "", part) for part in jockey[1:])),
        prev_jockey=previous[0] if has_previous else None,
        prev_jockey_rate=_percent(jockey[1:]) if "継続" in previous else _percent(previous),
        interval_days=_interval_days(rest),
        prev_body_weight=int(body_weight[1]) if body_weight else None,
        prev_body_diff=int(body_weight[2]) if body_weight and body_weight[2] else None,
        going_record=_record(block, "今回の馬場状態"),
        course_record=_record(block, "同競馬場"),
        distance_record=_record(block, "今回距離"),
        recent=_runs(re.findall(r"^\s*- \d走前：(.+)$", block, re.M)),
        grade_runs=_runs(re.findall(r"^\s*- (.+)$", grade_text, re.M)),
        grade_complete=N not in grade_heads and "未取得あり" not in grade_text,
        cancelled="取消" in title[4] or "除外" in title[4],
    )
