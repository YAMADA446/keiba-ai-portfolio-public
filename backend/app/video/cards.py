"""動画の場面と、画面に出す文字。数字・馬番・買い目は、すべて確定した記録から作る（AIに書かせない）。

DBも通信も使わない。同じ入力から、いつも同じ場面を返す。
"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from math import ceil

# 人気・オッズの言葉（app.llm.prompts.BLIND_WORDS と同じ）。cards は通信・AIの部品を読まないので、ここにも置く
BLIND_WORDS = ("人気", "オッズ", "単勝", "倍率", "支持率", "前評判", "odds", "popular")

SPEAKER = "ずんだもん"  # ボケ。昔の1人の台本は、すべてずんだもんのセリフ
PARTNER = "四国めたん"  # ツッコミ


@dataclass(frozen=True)
class Cast:
    """話し手。声は VOICEVOX の話者（立ち絵の character.json の voice で変えられる）。"""

    name: str
    voice: int  # VOICEVOX の話者（ノーマル）
    role: str
    folder: str  # 素材のフォルダ（ASSET_DIR の下）


CAST = {
    SPEAKER: Cast(SPEAKER, 3, "ボケ", "ずんだもん"),
    PARTNER: Cast(PARTNER, 2, "ツッコミ", "四国めたん"),
}
# 音声の規約で、動画内か説明欄に必要。話し手ごとに書く
CREDIT = " ".join(f"VOICEVOX:{name}" for name in CAST)
# 場面の BGM。結果の場面は的中なら勝ち、外れなら負け。まとめは黒字なら勝ち、赤字なら負け（表情と同じ決め方）
BGM_OF_MOOD = {"happy": "win", "sad": "lose"}
NOTICE = (
    "AIとプログラムによる予想です。当たることを約束するものではありません。",
    "馬券の購入は自己責任でお願いします。20歳未満の方は馬券を購入できません。",
)
MARKS = ("◎", "○", "▲", "△", "☆")
PAGE_TICKETS = 6  # 1つの画面に出す買い目の数。多いときは、セリフが進むごとに画面を切り替える

DATE = re.compile(
    r"(?<!\d)(?P<y>\d{4})(?:(?P<sep>[-/－／])(?P<m>\d{1,2})(?P=sep)(?P<d>\d{1,2})(?!\d)|年(?P<m2>\d{1,2})月(?P<d2>\d{1,2})日)"
)


def japanese_date(text: str) -> str:
    """文の中の日付を「2099年12月6日」の書き方にそろえる（全角の数字も半角にする）。日付でない数字の並びは、そのまま残す。"""

    def write(found: re.Match) -> str:
        month, day = int(found["m"] or found["m2"]), int(found["d"] or found["d2"])
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return found[0]
        return f"{int(found['y'])}年{month}月{day}日"

    return DATE.sub(write, text)


@dataclass(frozen=True)
class RaceFacts:
    """1レース分の、確定した記録。"""

    key: str
    venue: str
    number: int
    name: str
    marks: dict[str, list[tuple[int, str]]]  # 印 → [(馬番, 馬名)]
    reasons: dict[int, str]  # 馬番 → 採点の理由（AIの採点で保存したもの）
    umaban: frozenset[int]  # 出走する馬番（台本の検査に使う）
    tickets: list[str]  # 買い目（マークカードの書き方）
    points: int
    amount: int
    volatility: str = ""  # 波乱度。判定していなければ空
    ranks: dict[int, int] = field(default_factory=dict)  # 馬番 → 評価の順位（答え合わせと反省の動画で使う）
    # 保存済みの説明文は渡さない。人気・オッズを見て書いた文なので、台本に人気・オッズが混ざる（ADR 0011）


@dataclass(frozen=True)
class RaceResult:
    """1レース分の結果と、確定した買い目の答え合わせ（day_plans.settlement の値）。"""

    order: list[tuple[int, str]]  # 1〜3着の（馬番, 馬名）
    trifecta_payout: int | None  # 3連単の払戻（100円あたり）。読めなければ None
    hit: bool
    stake: int
    refund: int
    payout: int


@dataclass(frozen=True)
class Card:
    """1つの場面。台本の id と、画面に出す見出し・本文。"""

    id: str
    heading: str
    lines: list[str]
    facts: str = ""  # AIに渡す材料
    umaban: frozenset[int] = field(default_factory=frozenset)
    mood: str = "normal"  # 立ち絵の表情（normal/happy/sad）。結果から決める。AIには決めさせない
    placed: dict[int, int] = field(default_factory=dict)  # 結果の場面だけ：着順 → 馬番（台本の検査に使う）
    # 振り返りの場面（この日の結果・その年の収支・答え合わせ・反省・まとめ）だけ：前の場面。台本は、ここにある馬番と数字も話せる
    past: tuple["Card", ...] = ()
    # 買い目のある場面だけ：印など（はじめの画面）・買い目・点数と金額。lines は、この3つを全部つないだもの
    head: tuple[str, ...] = ()
    tickets: tuple[str, ...] = ()
    foot: str = ""

    def page(self, index: int, count: int) -> "Card":
        """セリフ count 個のうち index 番目（0から）のときの画面。買い目を省かず、どの画面も必ず1度は出す。"""
        if not self.tickets or count < 2:
            return self
        pages = min(ceil(len(self.tickets) / PAGE_TICKETS), count - 1)
        now = index * (pages + 1) // count
        if now == 0:
            return replace(self, lines=[*self.head, self.foot])
        size = ceil(len(self.tickets) / pages)
        shown = self.tickets[(now - 1) * size : now * size]
        return replace(self, lines=[f"買い目 {now}/{pages}", *shown, self.foot])

    @property
    def bgm(self) -> str:
        """BGM の種類（normal/win/lose）。表情と同じく結果から決める。AIには決めさせない。"""
        return BGM_OF_MOOD.get(self.mood, "normal")


def mentions_popularity(text: str) -> bool:
    flat = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()
    return any(word in flat for word in BLIND_WORDS)


def _horses(pairs: list[tuple[int, str]]) -> str:
    return "、".join(f"{n} {name}" for n, name in pairs)


def race_card(i: int, race: RaceFacts) -> Card:
    head = [f"{mark} {_horses(race.marks[mark])}" for mark in MARKS if race.marks.get(mark)]
    if race.volatility:
        head.append(f"波乱度：{race.volatility}")
    foot = f"{race.points}点 {race.amount:,}円"
    lines = [*head, *(f"買い目：{t}" for t in race.tickets), foot]
    # 人気・オッズの言葉を含む理由は、材料に入れない（AIに人気・オッズを話させない）
    reasons = [f"{n}番の採点理由：{text}" for n, text in race.reasons.items() if text and not mentions_popularity(text)]
    facts = "\n".join([f"レース：{race.venue}{race.number}R {race.name}", *lines, *reasons])
    return Card(
        id=f"race{i}",
        heading=f"{race.venue}{race.number}R {race.name}",
        lines=lines,
        facts=facts,
        umaban=race.umaban,
        head=tuple(head),
        tickets=tuple(race.tickets),
        foot=foot,
    )


def result_card(i: int, race: RaceFacts, result: RaceResult, with_ranks: bool = False) -> Card:
    """with_ranks なら、1〜3着の馬を、採点で何位にしていたかも出す。"""
    lines = [f"{n}着 {u} {name}" for n, (u, name) in enumerate(result.order, 1)]
    if result.trifecta_payout is not None:
        lines.append(f"3連単の払戻：{result.trifecta_payout:,}円（100円あたり）")
    ranked = [f"{n}着は{race.ranks[u]}位" for n, (u, _) in enumerate(result.order, 1) if u in race.ranks]
    if with_ranks and ranked:
        lines.append("採点の順位：" + "、".join(ranked))
    lines.append(f"的中 払戻 {result.payout:,}円" if result.hit else "不的中")
    lines.append(f"この買い目：投資 {result.stake:,}円" + (f"、返還 {result.refund:,}円" if result.refund else ""))
    return Card(
        id=f"race{i}result",
        heading=f"{race.venue}{race.number}R 結果",
        lines=lines,
        facts="\n".join([f"レース：{race.venue}{race.number}R {race.name}", *lines]),
        umaban=race.umaban,
        mood="happy" if result.hit else "sad",
        placed={n: u for n, (u, _) in enumerate(result.order, 1)},
    )


def _mood(profit: int) -> str:
    return "happy" if profit > 0 else "sad" if profit < 0 else "normal"


def _money(total: dict) -> list[str]:
    """投資・払戻・返還（あるときだけ）・収支・回収率。"""
    lines = [
        f"投資：{total['stake']:,}円",
        f"払戻：{total['payout']:,}円",
        f"収支：{total['profit']:+,}円",
    ]
    if total.get("refund"):
        lines.insert(2, f"返還：{total['refund']:,}円")
    if total.get("roi") is not None:
        lines.append(f"回収率：{total['roi']}%")
    return lines


def summary_card(total: dict, waiting: int, win5: dict | None) -> Card:
    lines = _money(total)
    if win5:
        lines.append(f"WIN5：的中 {win5['payout']:,}円" if win5["hit"] else "WIN5：不的中")
    if waiting:
        lines.append(f"結果待ち：{waiting}件（この集計に入っていません）")
    return Card("summary", "この日の結果", lines, facts="\n".join(lines), mood=_mood(total["profit"]))


def year_card(yearly: dict) -> Card:
    """その年の収支。yearly は services.yearly.balance の値（頼んだときの写し）。"""
    profit = yearly["profit"]
    lines = [
        f"{japanese_date(yearly['until'])}まで（{yearly['days']}開催日）",
        *_money(yearly),
    ]
    if yearly["waiting"]:
        lines.append(f"結果待ち：{yearly['waiting']}件（この集計に入っていません）")
    if yearly["other"]:
        lines.append("この日は、後で確定した別の予想で数えています")
    now = "黒字" if profit > 0 else "赤字" if profit < 0 else "収支は0円"
    note = (
        f"{yearly['year']}年1月1日から、確定した買い目の結果を足した累計（毎年0円から数え直す）。"
        f"今は{now}。実際に買った金額ではない"
    )
    return Card("year", f"{yearly['year']}年の収支", lines, facts="\n".join([note, *lines]), mood=_mood(profit))


def review_card(accuracy: dict) -> Card:
    """その日の答え合わせ。accuracy は review.settle.accuracy の値（買わなかったレースも含む）。"""
    n = accuracy["races"]

    def count(key: str) -> str:
        return f"{round(accuracy[key] * n / 100)}レース（{accuracy[key]}%）"

    near = sum(rank is not None and rank <= 5 for rank in accuracy["winner_ranks"])
    lines = [
        f"予想して結果が出たレース：{n}",
        f"◎が1着：{count('honmei_win')}",
        f"◎が3着以内：{count('honmei_place')}",
        f"1着の馬が採点5位以内：{near}レース",
        f"3着以内の馬の無印の割合：{accuracy['unmarked']}%",
    ]
    note = "この日に予想したレース全体の成績。買わなかったレースも含む"
    return Card("review", "予想の答え合わせ", lines, facts="\n".join([note, *lines]))


# 画面と話に出す名前。「プロンプト」は、見る人に分かる言葉を添える
REFLECT_NAMES = {"予想": "予想のプロンプト", "レース選び": "荒れるレースの選び方"}
MAX_HEADLINE = 90  # 画面に出す要約の長さ（下の字幕にかからない行数）
LEFT_OUT = "（一部は、この動画では紹介しません）"


def _edited(item: dict) -> str:
    if item["edits"]:
        return f"直した所：{item['edits']}か所"
    # 版があるのに理由を読み取れないとき。「なし」と言うと、事実と違う
    return "直した所：あり（数は未取得）" if item["version"] else "直した所：なし"


def _headline(item: dict) -> str:
    """画面に出す要約。文の切れ目まで入れる。まとめが残っていなければ、直した理由を出す。"""
    text = item["summary"] or (f"直した理由：{item['changes'][0]}" if item["changes"] else "")
    out = ""
    for sentence in re.split(r"(?<=。)", text):
        if len(out + sentence) > MAX_HEADLINE:
            break
        out += sentence
    return out or (f"{text[: MAX_HEADLINE - 1]}…" if text else "")


def reflect_card(i: int, item: dict) -> Card:
    """プロンプトの反省。item は services.videos.reflections の1件（話せない文は除いてある）。"""
    changes, held = item["changes"], item["held"]
    lines = [
        f"材料：{japanese_date(item['scope'])}の答え合わせ",
        _edited(item),
    ]
    if item["version"]:
        lines.append(f"直した版：v{item['version']}（{item['status']}）")
    if headline := _headline(item):
        lines.append(headline)
    name = REFLECT_NAMES[item["target"]]
    facts = [
        f"対象：{name}（AIに渡す指示書）",
        *lines[: 3 if item["version"] else 2],
        *([f"まとめ：{item['summary']}"] if item["summary"] else []),
        *(f"直した理由：{x}" for x in changes),
        *(f"気になったが、根拠が足りず直さなかったこと：{x}" for x in held),
        *([LEFT_OUT] if item["left_out"] else []),
    ]
    # AIが書いた文なので、材料の囲みの外に出さない
    text = "\n".join(facts).replace("<", "＜").replace(">", "＞")
    return Card(f"reflect{i}", f"反省：{name}", lines, facts=text)


def cards(
    date: str,
    style: str,
    types: list[str],
    races: list[RaceFacts],
    win5: dict | None,
    total: int,
    results: dict[str, RaceResult] | None = None,
    settled: dict | None = None,
    review: dict | None = None,
    yearly: dict | None = None,
    note: tuple[str, ...] = (),
) -> list[Card]:
    """場面の並び：はじめ → レースごと（結果があれば、その後に結果） → WIN5（買うときだけ） → この日の結果
    → その年の収支 → 答え合わせ → プロンプトの反省 → おわり。

    results（レースの key → 結果）と settled（day_plans.settlement）は、予想と結果の動画のときだけ渡す。
    review（VideoRow.review）は、答え合わせと反省の動画のときだけ、上の2つと一緒に渡す。
    yearly（services.yearly.balance）は、2027年からの動画に渡す。予想だけの動画では、この日の分を含まない。
    note は、確定の記録に添えた、はじめの場面に出す断り書き（予算を超えた理由など）。
    """
    with_results = settled is not None
    names = "・".join(f"{r.venue}{r.number}R" for r in races)
    said = [x for x in note if not mentions_popularity(x)]  # 人気・オッズに触れる断り書きは、画面にも材料にも出さない
    opening = [f"買うレース：{len(races)}レース", f"合計：{total:,}円（1点100円）", *said, f"方針：{style}"]
    opening.append("券種：" + "・".join(types))
    if review:
        opening.append("この動画：答え合わせと、プロンプトの反省")
    title = "答え合わせと反省" if review else "予想と結果" if with_results else "1日の予想まとめ"
    out = [
        Card(
            "opening",
            f"{japanese_date(date)} {title}",
            opening,
            facts="\n".join([*opening, f"レース：{names}" if names else "レース：なし"]),
        )
    ]
    for i, race in enumerate(races, 1):
        out.append(race_card(i, race))
        if with_results and (result := (results or {}).get(race.key)):
            out.append(result_card(i, race, result, review is not None))
    if win5 and not win5.get("skip"):
        legs = [
            f"{v}{n}R：{'・'.join(str(x) for x in pick)}"
            for (v, n), pick in zip(win5["legs"], win5["picks"], strict=True)
        ]
        lines = [*legs, f"{win5['points']}点 {win5['amount']:,}円"]
        picked = frozenset(x for pick in win5["picks"] for x in pick)
        out.append(Card("win5", "WIN5", lines, facts="\n".join(lines), umaban=picked))
    if with_results:
        summary = summary_card(settled["total"], settled["waiting"], settled.get("win5"))
        out.append(replace(summary, past=tuple(out)))
    if yearly:
        out.append(replace(year_card(yearly), past=tuple(out)))
    if review:
        looking_back = [review_card(review["accuracy"])] if review["accuracy"]["races"] else []
        looking_back += [reflect_card(i, x) for i, x in enumerate(review["reflections"], 1)]
        for card in looking_back:
            out.append(replace(card, past=tuple(out)))
    out.append(Card("closing", "まとめ", [*NOTICE, CREDIT], facts="\n".join(NOTICE), past=tuple(out)))
    return out
