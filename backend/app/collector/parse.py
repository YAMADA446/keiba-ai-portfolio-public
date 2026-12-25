"""JRAのHTMLを読む関数。通信はしない。"""

import re
import unicodedata
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from app.domain import Run

VENUES = ["札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"]
DAY = 86400


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def txt(el: Tag | None) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def squash(el: Tag | None) -> str:
    return re.sub(r"\s+", "", el.get_text()) if el else ""


def num(s: str) -> int | None:
    m = re.search(r"\d+", s.replace(",", ""))
    return int(m.group()) if m else None


def iso(s: str) -> str:
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    return f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}" if m else ""


def cname_of(a: Tag | None) -> str:
    if not a:
        return ""
    s = (a.get("href") or "") + " " + (a.get("onclick") or "")
    m = re.search(r"CNAME=([^\s\"'&]+)", s) or re.search(r"doAction\('[^']+',\s*'([^']+)'", s)
    return m[1].replace("%2F", "/") if m else ""


def grade_of(el: Tag | None) -> str:
    """JpnI〜IIIは、同じ数字のGと同じ扱いにする。"""
    if not el:
        return ""
    img = el.select_one("img[src*=grade]")
    raw = unicodedata.normalize("NFKC", img.get("alt", "") if img else txt(el))
    if "リステッド" in raw:
        return "L"
    m = re.search(r"(?:G|Jpn|J・G)(III|II|I)", raw)
    if m:
        return "G" + m[1]
    return "OP" if raw.strip() in ("OP", "オープン") else ""


def time_sec(s: str) -> float | None:
    m = re.fullmatch(r"(?:(\d+):)?(\d+\.\d)", s.strip())
    return round(int(m[1] or 0) * 60 + float(m[2]), 1) if m else None


def course(s: str) -> tuple[str, int | None]:
    surface = "障害" if "障" in s else "ダート" if "ダ" in s else "芝" if "芝" in s else ""
    return surface, num(s)


def top_entry(html: str) -> str:
    m = re.search(r"pw01dli00/\w+", html)
    return m[0] if m else "pw01dli00/F3"


def parse_meetings(html: str) -> list[dict]:
    out = []
    for a in soup(html).find_all("a"):
        c = cname_of(a)
        # 馬番が決まると「5回中山1日 馬番確定」のように、後ろに文字が付く
        m = re.match(r"(\d+)回(\D+?)(\d+)日(?=\s|$)", txt(a))
        d = re.search(r"(\d{4})(\d{2})(\d{2})/", c)
        if c.startswith("pw01drl") and m and d:
            item = {"cname": c, "label": m[0], "date": f"{d[1]}-{d[2]}-{d[3]}", "venue": m[2]}
            if item not in out:
                out.append(item)
    return out


def parse_race_list(html: str) -> list[dict]:
    out = {}
    for tr in soup(html).select("tbody tr"):
        a = tr.select_one("th.race_num a")
        if cname_of(a).startswith("pw01dde"):
            no = num(a.img.get("alt", "") if a.img else txt(a))
            out[no] = {
                "number": no,
                "cname": cname_of(a),
                "name": txt(tr.select_one("td.race_name")),
                "time": txt(tr.select_one("td.time")),
            }
    return [out[k] for k in sorted(out)]


@dataclass
class Entry:
    umaban: int | None
    waku: int | None
    name: str
    horse: str
    sex: str
    age: int
    weight: float | None
    sire: str
    damsire: str
    jockey: str
    jockey_cname: str
    cancelled: bool
    trainer: str = "未取得"
    past: list[Run] = field(default_factory=list)


@dataclass
class Card:
    name: str
    date: str
    venue: str
    number: int
    meeting_no: int
    meeting_day: int
    surface: str
    distance: int
    direction: str
    class_name: str
    grade: str
    weight_rule: str
    going: str | None
    weather: str
    start_time: str
    entries: list[Entry]


def _past(td: Tag) -> Run | None:
    date = iso(txt(td.select_one(".date")))
    if not date:
        return None
    surface, dist = course(squash(td.select_one(".dist")))
    fin = squash(td.select_one(".fin .time"))
    m = re.search(r"-?\d+\.\d", fin)
    gap = abs(float(m[0])) if m else None
    place = squash(td.select_one(".place_line > .place")).replace("着", "")
    c4 = td.select_one('li[title^="4コーナー"]')
    # 障害レースは「1F」（最後の1ハロン）を出す。「3F」と書かれた値だけを読む
    f3 = re.search(r"3F\s*(\d+\.\d)", squash(td.select_one(".f3")))
    cls = td.select_one(".r_class")
    g = grade_of(cls)
    won = place == "1"
    return Run(
        date=date,
        venue=squash(td.select_one(".rc")),
        surface=surface,
        distance=dist,
        going=squash(td.select_one(".condition")),
        race_name=txt(td.select_one(".race_line .name")),
        grade=g,
        class_name="" if g else txt(cls) or txt(td.select_one(".race_line .name")),
        field_size=num(squash(td.select_one(".place_line .max"))),
        umaban=num(squash(td.select_one(".place_line .gate"))),
        place=place,
        margin=0.0 if won else gap if place.isdigit() else None,
        runner_up_gap=gap if won else None,
        corner4=num(squash(c4)),
        jockey=txt(td.select_one(".info_line1 .jockey")),
        body_weight=num(squash(td.select_one(".h_weight"))),
        last3f=float(f3[1]) if f3 else None,
    )


def _trainer(td: Tag | None) -> str:
    """調教師と所属（美浦・栗東）。例：架空 一郎（栗東）。載っていなければ「未取得」。"""
    p = td.select_one("p.trainer") if td else None
    if not p:
        return "未取得"
    division = p.select_one(".division")
    where = squash(division).strip("()（）") if division else ""
    # ページの木は書き換えず、所属の文字だけを名前から除く
    name = "".join(s for s in p.find_all(string=True) if not division or s.parent is not division)
    name = re.sub(r"\s+", " ", name).strip()
    if not name:
        return "未取得"
    return f"{name}（{where}）" if where else name


def parse_card(html: str) -> Card:
    if "出馬表の掲載は終了" in html:
        raise ValueError("出馬表の掲載が終了しています")
    root = soup(html).select_one("#syutsuba")
    if not root:
        raise ValueError("出馬表が見つかりません")
    head = txt(root.select_one(".cell.date"))
    m = re.search(r"(\d+)回(\D+?)(\d+)日", head)
    c = squash(root.select_one(".cell.course"))
    d = re.search(r"([\d,]+)メートル[（(](.+?)[）)]", c)
    if not m or not d:
        raise ValueError("レースの基本情報を読めません")
    detail = d[2]
    surface = (
        "障害"
        if "障害" in detail or "障害" in txt(root.select_one(".cell.category")) + txt(root.select_one("h2"))
        else course(detail)[0]
    )
    direction = "直線" if "直" in detail else "左" if "左" in detail else "右" if "右" in detail else ""
    going = None
    base = txt(root.select_one(".race_header"))
    g = re.search(("ダート" if surface == "ダート" else "芝") + r"\s*[：:]?\s*(稍重|不良|良|重)(?:\s|$)", base)
    if g:
        going = g[1]
    sky = re.search(r"天候\s*[：:]?\s*(小雨|小雪|曇|晴|雨|雪)(?:\s|$)", base)
    entries = []
    for tr in root.select("tbody tr"):
        a = tr.select_one("td.horse .name a")
        if not a:
            continue
        age = re.match(r"(牡|牝|せん|セン)(\d+)", squash(tr.select_one("p.age")))
        mare = squash(tr.select_one(".bloodmare"))
        w = tr.select_one("td.waku img")
        jp = tr.select_one("td.jockey p.jockey")
        weight = re.search(r"\d+\.\d", squash(tr.select_one("td.jockey p.weight")))
        mark = re.search(r"[▲△☆◇★]", squash(tr.select_one("td.jockey")))
        name = txt(jp)
        if mark and mark[0] not in name:
            name = mark[0] + name
        sire = re.sub(r"^父[：:]", "", squash(tr.select_one(".sire")))
        ds = re.search(r"母の父[：:](.+?)[)）]?$", mare)
        lead = squash(tr.select_one("td.jockey")) + squash(tr.select_one("td.horse"))
        no = squash(tr.select_one("td.num"))
        entries.append(
            Entry(
                umaban=num(no),
                waku=num(w.get("alt", "")) if w else None,
                name=txt(a),
                horse=cname_of(a),
                sex="セン" if age and age[1] in ("せん", "セン") else age[1] if age else "不明",
                age=int(age[2]) if age else 0,
                weight=float(weight[0]) if weight else None,
                sire=sire or "未取得",
                damsire=ds[1] if ds else "未取得",
                jockey=name or "未取得",
                jockey_cname=cname_of(jp.a if jp else None),
                # 馬番が決まった後の取消は、馬番の欄が数字から「取消」「除外」に変わる
                trainer=_trainer(tr.select_one("td.horse")),
                cancelled=any(x in lead for x in ("出走取消", "競走除外", "発走除外"))
                or any(x in no for x in ("取消", "除外")),
                past=[p for p in (_past(td) for td in tr.select("td.past")) if p],
            )
        )
    img = root.select_one(".race_number img")
    race_name = root.select_one(".race_name")
    return Card(
        name=txt(race_name) or txt(root.select_one("h2")),
        date=iso(head),
        venue=m[2].split()[-1],
        number=num(img.get("alt", "")) if img else 0,
        meeting_no=int(m[1]),
        meeting_day=int(m[3]),
        surface=surface,
        distance=num(d[1]),
        direction=direction,
        class_name=txt(root.select_one(".cell.class")),
        grade=grade_of(root.select_one("h2")) or ("OP" if "オープン" in txt(root.select_one(".cell.class")) else ""),
        weight_rule=txt(root.select_one(".cell.weight")) or "未取得",
        going=going,
        weather=sky[1] if sky else "",
        start_time=re.sub(r"発走時刻：?\s*", "", txt(root.select_one(".cell.time"))).strip(),
        entries=entries,
    )


@dataclass
class HorseRun:
    run: Run
    cname: str
    rated: bool
    seconds: float | None


def parse_horse(html: str) -> list[HorseRun]:
    out = []
    for tr in soup(html).select("#race_unit tbody tr"):
        td = tr.find_all("td", recursive=False)
        if len(td) < 14 or not iso(txt(td[0])):
            continue
        surface, dist = course(squash(td[3]))
        g = grade_of(td[2].select_one(".grade_icon"))
        rated = bool(squash(td[12]))
        name = txt(td[2].a) or txt(td[2])
        out.append(
            HorseRun(
                Run(
                    date=iso(txt(td[0])),
                    venue=squash(td[1]),
                    surface=surface,
                    distance=dist,
                    going=squash(td[4]),
                    race_name=name,
                    grade=g,
                    field_size=num(squash(td[5])),
                    place=squash(td[7]),
                    jockey=txt(td[8]),
                    body_weight=num(squash(td[10])),
                    margin=0.0 if squash(td[7]) == "1" else None,
                ),
                cname_of(td[2].a),
                rated,
                time_sec(squash(td[11])),
            )
        )
    return out


def parse_jockey(html: str) -> tuple[float | None, str]:
    """本年のJRA合計の勝率（%）と、重賞成績ページのCNAME。"""
    s = soup(html)
    rate = None
    for tr in s.select("#year_record tr"):
        if txt(tr.th) == "JRA合計":
            v = [squash(x) for x in tr.find_all("td")]
            if len(v) >= 8 and v[6].replace(",", "").isdigit() and int(v[6].replace(",", "")):
                rate = round(int(v[0]) / int(v[6].replace(",", "")) * 100, 1)
    link = next((cname_of(a) for a in s.find_all("a") if txt(a) == "重賞成績"), "")
    return rate, link


def parse_graded(html: str, year: int) -> int:
    count, current = 0, None
    table = soup(html).select_one("#meikan_jockey_graderace table")
    for tr in table.select("tbody tr") if table else []:
        if tr.th:
            current = num(txt(tr.th))
        count += current == year and bool(tr.find("td"))
    return count


@dataclass
class Result:
    class_name: str
    grade: str
    best: float | None
    second: float | None
    rows: dict[str, dict]


def parse_result(html: str) -> Result:
    s = soup(html)
    rows, times = {}, []
    for tr in s.select("tbody tr"):
        a = tr.select_one("td.horse a")
        if not a or not tr.select_one("td.place"):
            continue
        place, t = squash(tr.select_one("td.place")), time_sec(squash(tr.select_one("td.time")))
        if place.isdigit() and t is not None:
            times.append((int(place), t))
        rows[txt(a)] = {
            "place": place,
            "seconds": t,
            "umaban": num(squash(tr.select_one("td.num"))),
            "corner4": num(squash(tr.select_one('li[title^="4コーナー"]'))),
            "last3f": time_sec(squash(tr.select_one("td.f_time"))),
        }
    times.sort()
    cls = txt(s.select_one(".cell.class"))
    g = grade_of(s.select_one(".race_title h2")) or ("OP" if "オープン" in cls else "")
    return Result(cls, g, times[0][1] if times else None, times[1][1] if len(times) > 1 else None, rows)


# ---- オッズ・結果・WIN5 ----
def parse_links(html: str, prefix: str) -> list[str]:
    return list(dict.fromkeys(re.findall(re.escape(prefix) + r"[0-9A-Za-z]+/[0-9A-F]{2}", html)))


def race_of(cname: str) -> tuple[str, int, str] | None:
    """CNAMEから（競馬場, レース番号, 日付）。例: pw151ou1008202605021120261108Z/20"""
    m = re.search(r"(0[1-9]|10)(20\d{2})(\d{2})(\d{2})(\d{2})(20\d{2})(\d{2})(\d{2})Z?/", cname)
    return (VENUES[int(m[1]) - 1], int(m[5]), f"{m[6]}-{m[7]}-{m[8]}") if m else None


def meeting_date(cname: str) -> str:
    m = re.search(r"(20\d{2})(\d{2})(\d{2})Z?/", cname)
    return f"{m[1]}-{m[2]}-{m[3]}" if m else ""


def parse_odds(html: str) -> tuple[dict[int, float], list[int]]:
    """単勝オッズ {馬番: 倍率} と、取消・除外の馬番。"""
    odds, out = {}, []
    for tr in soup(html).select("#odds_list table.tanpuku tbody tr"):
        n, v = num(squash(tr.select_one("td.num"))), squash(tr.select_one("td.odds_tan"))
        if n is None:
            continue
        if re.fullmatch(r"[\d,]+\.\d", v):
            odds[n] = float(v.replace(",", ""))
        elif "取消" in squash(tr) or "除外" in squash(tr):
            out.append(n)
    return odds, out


def parse_body_weights(html: str) -> dict[int, list[int | None]] | None:
    """単勝・複勝のページにある当日の馬体重 {馬番: [体重, 増減]}。発表前の空欄は入れない。

    「計不」（量れなかった）は [None, None]。馬体重の欄が1つもないページは、発表前と言えないので None。
    """
    out: dict[int, list[int | None]] = {}
    found = False
    for tr in soup(html).select("#odds_list table.tanpuku tbody tr"):
        n, cell = num(squash(tr.select_one("td.num"))), tr.select_one("td.h_weight")
        found = found or cell is not None
        if n is None or cell is None:
            continue
        text = squash(cell)
        # 増減の代わりに「(初出走)」などの文字が入ることがある。そのときの増減は None
        m = re.fullmatch(r"(\d{3})(?:\(([+-]?\d+)\)|\([^)]*\))?", text)
        if m:
            out[n] = [int(m[1]), int(m[2]) if m[2] is not None else None]
        elif "計不" in text:
            out[n] = [None, None]
    return out if found else None


def parse_trifecta_odds(html: str) -> dict[tuple[int, int, int], float]:
    """3連単オッズ {(1着, 2着, 3着): 倍率}。数字でない所（取消・発売なし）は入れない。"""
    odds = {}
    for li in soup(html).select(".tan3_list > li"):
        places = [num(squash(x)) for x in li.select(".p_line .num")]
        if len(places) != 2 or None in places:
            continue
        for tr in li.select("table tr"):
            third, v = num(squash(tr.select_one("th"))), squash(tr.select_one("td"))
            if third is not None and re.fullmatch(r"[\d,]+\.\d", v):
                odds[(places[0], places[1], third)] = float(v.replace(",", ""))
    return odds


def odds_time(html: str) -> str:
    """いつのオッズか。ページの文のまま（例：12時46分現在オッズ）。なければ空。"""
    return txt(soup(html).select_one(".refresh_line .time"))


def popularity(odds: dict[int, float]) -> dict[int, int]:
    return {u: i for i, (u, _) in enumerate(sorted(odds.items(), key=lambda x: (x[1], x[0])), 1)}


PAY = {
    "win": "単勝",
    "place": "複勝",
    "wakuren": "枠連",
    "wide": "ワイド",
    "umaren": "馬連",
    "umatan": "馬単",
    "trio": "3連複",
    "tierce": "3連単",
}


def parse_payouts(html: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for cls, name in PAY.items():
        for line in soup_cached(html).select(f".refund_area li.{cls} .line"):
            k, y = squash(line.select_one(".num")), num(squash(line.select_one(".yen")))
            if re.fullmatch(r"\d+(-\d+)*", k) and y:
                out.setdefault(name, {})[k] = y
    return out


def trifecta_yen(payouts: dict[str, dict[str, int]], order: list[int]) -> int | None:
    """3連単の払戻（100円あたり）。払戻の表から取る。表になければ None。

    レース後の失格では着順だけが繰り上がり、払戻は元のまま残る。着順どおりの組番がなければ、表の最初を使う。
    同着で当たりが2通り以上あるときは、着順どおりの組番を使う。
    """
    table = payouts.get("3連単", {})
    return table.get("-".join(map(str, order))) or next(iter(table.values()), None)


_last: list = ["", None]


def soup_cached(html: str) -> BeautifulSoup:
    if _last[0] != html:
        _last[:] = [html, soup(html)]
    return _last[1]


def parse_top3(html: str) -> tuple[list[int], list[int]]:
    """1〜3着の馬番と、取消・除外の馬番。"""
    order, out = [], []
    for tr in soup_cached(html).select("tbody tr"):
        if not tr.select_one("td.place") or not tr.select_one("td.horse"):
            continue
        p, n = squash(tr.select_one("td.place")), num(squash(tr.select_one("td.num")))
        if p.isdigit() and int(p) <= 3 and len(order) < 3 and n:
            order.append(n)
        elif ("取消" in p or "除外" in p) and n:
            out.append(n)
    return order, out


def parse_win5(html: str) -> dict | None:
    t = soup(html).select_one(".result_detail table")
    if not t:
        return None
    legs, winners = [], []
    for td in t.select("tr.race td"):
        v, n = squash(td.select_one(".rc")), num(squash(td.select_one("span.num")))
        if v and n:
            legs.append([v, n])
    for td in t.select("tr.horse td"):
        winners.append([num(squash(x)) for x in td.select(".num span") if num(squash(x))])
    if len(legs) != 5:
        return None
    body = txt(soup(html).select_one("#contentsBody"))
    m = re.search(r"的中馬番.*?払戻金\s*([\d,]+)\s*円", body)
    return {
        "legs": legs,
        "winners": winners if len(winners) == 5 and all(winners) else None,
        "payout": int(m[1].replace(",", "")) if m else None,
    }


# ---- 過去レース結果（ADR 0007）。分析だけに使い、採点には渡さない ----
def parse_month_links(html: str) -> dict[str, str]:
    """月のページへのリンク {"YYYY-MM": CNAME}。検索ページ自身（999999）は月ではないので除く。"""
    out: dict[str, str] = {}
    for c in re.findall(r"pw01skl[01]0\d{6}/[0-9A-F]{2}", html):
        ym = c[9:15]
        if 1 <= int(ym[4:]) <= 12:
            out.setdefault(f"{ym[:4]}-{ym[4:]}", c)
    return out


def odds_link(html: str) -> str:
    """結果のページにある、そのレースのオッズのページ。なければ空。"""
    found = parse_links(html, "pw151ou")
    return found[0] if found else ""


def _text_or_none(el: Tag | None) -> str | None:
    return squash(el) or None


def horse_id(cname: str) -> str | None:
    """馬の番号（10桁）。識別子の前後はページによって変わる（同じ馬でも 10… と 00… がある）ので、番号だけを取る。"""
    m = re.match(r"pw01dud\d{2}(\d{10})(?:/|$)", cname)
    return m[1] if m else None


# 馬ごとの走りの中身（ADR 0007 の追記）。前からある過去の結果には、後から足す
RUN_DETAILS = ("name", "horse_id", "seconds", "last3f", "corners", "trainer")


def _run_details(tr: Tag) -> dict:
    """馬名・走破タイム・上がり3F・コーナーの通過順位（コーナーの番号 → 順位）・調教師。読めない値は None。"""
    corners = {}
    for li in tr.select("td.corner li"):
        m = re.match(r"([1-4])コーナー", li.get("title", ""))
        if m and (place := num(squash(li))) is not None:
            corners[m[1]] = place
    return {
        "name": txt(tr.select_one("td.horse a")) or None,
        "horse_id": horse_id(cname_of(tr.select_one("td.horse a"))),
        "seconds": time_sec(squash(tr.select_one("td.time"))),
        "last3f": time_sec(squash(tr.select_one("td.f_time"))),
        "corners": corners or None,
        "trainer": txt(tr.select_one("td.trainer")) or None,
    }


def parse_past_race(html: str) -> dict:
    """過去のレースの条件・着順・人気・払戻。読めない値は None にする。"""
    s = soup(html)
    head = s.select_one(".race_header")
    detail = squash(head.select_one(".cell.course")) if head else ""
    d = re.search(r"([\d,]+)メートル[（(](.+?)[）)]", detail)
    category = squash(head.select_one(".cell.category")) if head else ""
    surface = None
    if d:
        surface = "障害" if "障害" in d[2] or "障害" in category else course(d[2])[0] or None
    direction = None
    if d:
        direction = "直線" if "直" in d[2] else "左" if "左" in d[2] else "右" if "右" in d[2] else None
    going = None
    if head and surface:
        li = head.select_one("li.durt" if surface == "ダート" else "li.turf")
        going = _text_or_none(li.select_one(".txt")) if li else None
    weather = head.select_one("li.weather .txt") if head else None
    t = re.search(r"(\d{1,2})時(\d{2})分", squash(head.select_one(".cell.time"))) if head else None
    runners = []
    for tr in s.select("tbody tr"):
        if not tr.select_one("td.place") or not tr.select_one("td.horse"):
            continue
        place = squash(tr.select_one("td.place"))
        if "取消" in place or "除外" in place:
            continue
        age = re.fullmatch(r"(牡|牝|せん|セン)(\d+)", squash(tr.select_one("td.age")))
        weight = re.search(r"\d+(\.\d)?", squash(tr.select_one("td.weight")))
        body = re.match(r"\d+", squash(tr.select_one("td.h_weight")))
        runners.append(
            {
                "umaban": num(squash(tr.select_one("td.num"))),
                "place": place,
                "pop": num(squash(tr.select_one("td.pop"))),
                "sex": ("せん" if age[1] == "セン" else age[1]) if age else None,
                "age": int(age[2]) if age else None,
                "weight": float(weight[0]) if weight else None,
                "jockey": txt(tr.select_one("td.jockey")) or None,
                "body_weight": int(body[0]) if body else None,
                **_run_details(tr),
            }
        )
    order, out = parse_top3(html)
    pay = parse_payouts(html)
    return {
        "date": iso(squash(head.select_one(".cell.date"))) or None if head else None,
        "start_time": f"{int(t[1]):02}:{t[2]}" if t else None,
        "name": txt(s.select_one(".race_title .race_name")) or None,
        # 見出しがあって格付けの印がないときは空（重賞ではない）。見出しが読めないときは None
        "grade": grade_of(title) if (title := s.select_one(".race_title h2")) else None,
        "category": category or None,
        "class_name": _text_or_none(head.select_one(".cell.class")) if head else None,
        "weight_rule": _text_or_none(head.select_one(".cell.weight")) if head else None,
        "surface": surface,
        "distance": num(d[1]) if d else None,
        "direction": direction,
        "going": going,
        "weather": _text_or_none(weather),
        "starters": len(runners),
        "runners": runners,
        "top3": order,
        "cancelled": out,
        "trifecta": trifecta_yen(pay, order),
        "payouts": pay,
    }
