"""テスト用の架空ページ。

実在のページは著作物なので置かない。読み取りに必要なタグの形だけを再現し、
馬名・騎手名・成績はすべて架空にする。
"""

DAY = "20990606"


def link(path: str, cname: str, text: str) -> str:
    return f"""<a href="#" onclick="return doAction('/JRADB/{path}.html', '{cname}');">{text}</a>"""


def grade_icon(alt: str) -> str:
    return f'<span class="grade_icon"><img src="/JRADB/img/grade/icon.png" alt="{alt}" /></span>' if alt else ""


def corners(last: int) -> str:
    return f'<ul><li title="1コーナー通過順位">9</li><li title="4コーナー通過順位">{last}</li></ul>'


def past(
    date, venue, race, grade, place, size, distance, seconds, winner, gap, corner4, jockey, weight, last3f=""
) -> str:
    return f"""
    <td class="past"><div class="date">{date}</div><div class="rc">{venue}</div>
      <div class="race_line"><div class="name">{race}</div><div class="r_class">{grade_icon(grade)}</div></div>
      <div class="place_line"><div class="place">{place}<span>着</span></div>
        <div class="num"><span class="max">{size}<span>頭</span></span><span class="gate">5<span>番</span></span></div></div>
      <div class="info_line1"><div class="jockey">{jockey}</div></div>
      <span class="dist">{distance}</span><p class="time">{seconds}</p><span class="condition">良</span>
      <p class="h_weight">{weight}<span>kg</span></p>{corners(corner4)}
      <div class="f3">{f"3F {last3f}" if last3f else ""}</div>
      <p class="fin">{winner}<span class="time">({gap})</span></p></td>"""


def entry(number: int, *, numbered: bool = True, cancelled: bool = False, scratched: str = "") -> str:
    """scratched は、馬番が決まった後の取消・除外。馬番の欄が、数字から「取消」などの文字に変わる。"""
    num = f'<span class="cap">{scratched}</span>' if scratched else number if numbered else ""
    waku = f'<img src="/w.png" alt="枠{(number + 1) // 2}白" />' if numbered else ""
    runs = ""
    if number == 1:
        runs = past(
            "2099年5月8日",
            "京都",
            "架空記念",
            "GⅢ",
            4,
            16,
            "1800ダ",
            "1:50.2",
            "ソラノ",
            "0.6",
            8,
            "架空 太郎",
            510,
            "36.4",
        ) + past("2099年4月1日", "阪神", "架空賞", "", 1, 16, "2000ダ", "2:05.3", "ウミノ", "0.1", 2, "架空 太郎", 506)
    return f"""
    <tr><td class="waku">{waku}</td><td class="num">{num}</td>
      <td class="horse"><div class="name"><a href="/JRADB/accessU.html?CNAME=pw01dud00209910000{number}/0{number}">テストホース{number}</a></div>
        {"出走取消" if cancelled else ""}
        <ul><li class="sire"><span>父：</span>カクウノチチ</li>
        <li class="mare">母<span class="bloodmare">(母の父：カクウノソフ)</span></li></ul>
        {'<p class="trainer">架空 一郎<span class="division">(栗東)</span></p>' if number == 1 else ""}</td>
      <td class="jockey"><p class="age">牡4/鹿</p><p class="weight">57.0<span>kg</span></p>
        <p class="jockey">{link("accessK", "pw04kmk00000" + str(number) + "/0" + str(number), "架空 太郎")}</p></td>{runs}</tr>"""


def card(*, numbered: bool = True, scratched: str = "", baba: str = "") -> str:
    """baba は、発表中の天候と馬場（例：天候 雨 ダート 重）。発表の前は空。"""
    rows = "".join(
        entry(n, numbered=numbered, cancelled=n == 4, scratched=scratched if n == 3 else "") for n in range(1, 5)
    )
    return f"""
    <div id="syutsuba"><table><caption><div class="race_header">
      <div class="cell date">2099年6月6日（土曜） 4回中京2日</div><div class="cell time">発走時刻：<strong>15時40分</strong></div>
      <div class="cell baba">{baba}</div>
      <div class="race_number"><img alt="11レース" /></div>
      <h2><span class="race_name">架空カップ{grade_icon("GⅠ")}</span></h2>
      <div class="cell category">3歳以上</div><div class="cell class">オープン</div><div class="cell weight">定量</div>
      <div class="cell course">コース：1,800<span>メートル</span><span>（ダート・左）</span></div>
    </div></caption><tbody>{rows}</tbody></table></div>"""


def horse() -> str:
    runs = [
        ("2099年5月8日", "京都", "架空記念", "GⅢ", "ダ1800", "良", 4, 510, "1:50.2"),
        ("2099年4月1日", "阪神", "架空賞", "", "ダ2000", "良", 1, 506, "2:05.3"),
        ("2099年3月1日", "中京", "3歳1勝クラス", "", "ダ1800", "稍重", 2, 500, "1:52.0"),
        ("2099年2月1日", "東京", "3歳未勝利", "", "芝1600", "良", 9, 498, "1:36.0"),
        ("2099年1月5日", "中山", "3歳未勝利", "", "ダ1800", "良", "取消", "", ""),
    ]
    rows = "".join(
        f"""<tr><td class="date">{date}</td><td>{venue}</td><td class="race"><a href="#">{race}</a>{grade_icon(grade)}</td>
        <td>{course}</td><td>{going}</td><td>16</td><td></td><td>{place}</td>
        <td class="jockey">{link("accessK", "pw04kmk000001/01", "架空 太郎")}</td><td>57.0</td><td>{weight}</td>
        <td>{seconds}</td><td class="rate"></td><td class="horse"></td></tr>"""
        for date, venue, race, grade, course, going, place, weight, seconds in runs
    )
    return f'<ul><li id="race_unit"><table><tbody>{rows}</tbody></table></li></ul>'


def jockey() -> str:
    cells = "".join(f"<td>{n}</td>" for n in (63, 52, 46, 52, 40, 404, 657, "0.096"))
    menu = link("accessK", "pw04kjs000001/02", "重賞成績")
    return f'{menu}<div id="year_record"><table><tr><th>JRA合計</th>{cells}</tr></table></div>'


def graded() -> str:
    return """<div id="meikan_jockey_graderace"><table><tbody>
      <tr><th>2099年</th><td>架空S</td><td>A</td></tr><tr><th>2098年</th><td>架空T</td><td>B</td></tr>
      <tr><td>架空U</td><td>C</td></tr></tbody></table></div>"""


def result() -> str:
    # 着, 馬番, 馬名, タイム, 4角, 上がり3F（空は表示なし）
    finishers = [
        (1, 11, "ソラノ", "1:49.6", 3, "35.8"),
        (2, 8, "ウミノ", "1:49.8", 1, "36.1"),
        (3, 3, "ヤマノ", "1:50.1", 3, ""),
    ]
    rows = "".join(
        f"""<tr><td class="place">{place}</td><td class="num">{number}</td><td class="horse"><a href="#">{name}</a></td>
        <td class="time">{seconds}</td><td class="corner">{corners(corner)}</td><td class="f_time">{last3f}</td></tr>"""
        for place, number, name, seconds, corner, last3f in finishers
    )
    rows += '<tr><td class="place">取消</td><td class="num">5</td><td class="horse"><a href="#">カワノ</a></td></tr>'
    payouts = {
        "win": [("11", "450")],
        "place": [("11", "170"), ("8", "260"), ("3", "1,840")],
        "wakuren": [("4-6", "1,330")],
        "wide": [("8-11", "570"), ("3-11", "9,300"), ("3-8", "10,710")],
        "umaren": [("8-11", "1,670")],
        "umatan": [("11-8", "3,440")],
        "trio": [("3-8-11", "68,340")],
        "tierce": [("11-8-3", "271,010")],
    }
    blocks = "".join(
        f'<li class="{name}">'
        + "".join(
            f'<div class="line"><div class="num">{n}</div><div class="yen">{yen}円</div></div>' for n, yen in lines
        )
        + "</li>"
        for name, lines in payouts.items()
    )
    return f"""<div class="race_title"><h2>架空記念{grade_icon("GⅢ")}</h2></div><div class="cell class">オープン</div>
      <table><tbody>{rows}</tbody></table><div class="refund_area">{blocks}</div>"""


def odds() -> str:
    values = {1: "17.9", 2: "52.8", 3: "117.1", 4: "3.6", 5: "22.0", 6: "取消"}
    # 当日の馬体重。発表の前は空。「計不」は量れなかった印
    weights = {1: "524 (+4)", 2: "480 (0)", 3: "", 4: "計不", 5: "500(-12)", 6: ""}
    rows = "".join(
        f'<tr><td class="num">{n}</td><td class="horse">テストホース{n}</td><td class="odds_tan">{v}</td>'
        f'<td class="h_weight">{weights[n]}</td></tr>'
        for n, v in values.items()
    )
    return f'<div id="odds_list"><table class="tanpuku"><tbody>{rows}</tbody></table></div>'


def win5(winners: list[int] | None, payout: str) -> str:
    legs = [("阪神", 10), ("中山", 10), ("中京", 11), ("阪神", 11), ("中山", 11)]
    races = "".join(f'<td><span class="rc">{v}</span><span class="num">{n}</span></td>' for v, n in legs)
    horses = "".join(f'<td><div class="num"><span>{n}</span></div></td>' for n in winners or [])
    return f"""<div id="contentsBody"><div class="result_detail"><table><tbody>
      <tr class="race">{races}</tr><tr class="horse">{horses}</tr></tbody></table></div>
      <p>的中馬番 {payout}</p></div>"""


def meetings() -> str:
    venues = {"中山": "06", "阪神": "09", "中京": "07"}
    items = [
        link("accessD", f"pw01drl00{code}209904020{day}{date}/AA", f"4回{venue}{day}日")
        for day, date in ((1, "20990606"), (2, "20990607"))
        for venue, code in venues.items()
    ]
    return "".join(items) + link("access5", "pw17hde01209906061/BB", "WIN5")


def race_list() -> str:
    rows = "".join(
        f"""<tr><th class="race_num"><a href="/JRADB/accessD.html?CNAME=pw01dde010720990402{n:02}{DAY}/{n:02}">
        <img alt="{n}レース" /></a></th><td class="time">10時00分</td><td class="race_name">架空戦</td></tr>"""
        for n in range(1, 13)
    )
    return f"<table><tbody>{rows}</tbody></table>"


# ---- 過去レース結果検索（ADR 0007）。2099年12月を表示中とする ----
PAST_TOP = "pw01skl00999999/B3"


def past_search() -> str:
    # 自分自身へのリンク（999999）は、月として読まない
    return (
        link("accessS", PAST_TOP, "過去レース結果検索")
        + link("accessS", "pw01skl10209812/A1", "前年")
        + link("accessS", "pw01skl10209911/B2", "2099年11月")
    )


def past_month() -> str:
    """2099年11月。開催日2つと、ほかの月の開催日（読まない）。"""
    return (
        link("accessS", "pw01srl10072099040120991105/C1", "4回中京1日")
        + link("accessS", "pw01srl10072099040220991106/C2", "4回中京2日")
        + link("accessS", "pw01srl10072099030820991030/C3", "3回中京8日")
        + link("accessS", "pw01skl10209811/D1", "前年")
        + link("accessS", "pw01skl10209910/D2", "2099年10月")
    )


def past_day(day: str) -> str:
    races = "".join(link("accessS", f"pw01sde100720990401{n:02}2099110{day}/{n:02}", f"{n}R") for n in (1, 2))
    return races + link("accessS", "pw01sde1007209903081120991030/EE", "別の日")


def past_result(*, header: bool = True) -> str:
    rows = [
        # 着, 馬番, 馬名, 性齢, 斤量, 騎手, 馬体重, 人気
        ("1", 7, "ソラノ", "牡4", "57.0", "架空 太郎", "466(0)", "12"),
        ("2", 3, "ウミノ", "牝5", "55.0", "架空 次郎", "480(-2)", "1"),
        ("3", 11, "ヤマノ", "せん6", "57.0", "架空 三郎", "502(+4)", "15"),
        ("4", 1, "カワノ", "牡3", "56.0", "架空 四郎", "450(+2)", ""),
    ]
    body = "".join(
        f"""<tr><td class="place">{p}</td><td class="waku"></td><td class="num">{n}</td>
        <td class="horse">{link("accessU", f"pw01dud10{2095100000 + n}/{n:02}", name)}</td>
        <td class="age">{age}</td><td class="weight">{w}</td>
        <td class="jockey">{j}</td><td class="time">1:36.{p}</td><td class="corner">{corners(n)}</td>
        <td class="f_time">3{p}.5</td><td class="h_weight">{hw}</td><td class="trainer">架空 {name}師</td>
        <td class="pop">{pop}</td></tr>"""
        for p, n, name, age, w, j, hw, pop in rows
    )
    body += '<tr><td class="place">取消</td><td class="num">5</td><td class="horse"><a href="#">モリノ</a></td></tr>'
    head = (
        f"""<div class="race_header"><div class="cell date">2099年11月5日（土曜） 4回中京1日</div>
      <div class="cell time">発走時刻：<strong>15時10分</strong></div>
      <div class="cell baba"><ul><li class="weather"><span class="cap">天候</span><span class="txt">曇</span></li>
        <li class="durt"><span class="cap">ダート</span><span class="txt">稍重</span></li></ul></div>
      <div class="race_title"><h2><span class="race_name">架空ステークス</span>{grade_icon("GⅢ")}</h2>
        <div class="cell category">サラ系3歳以上</div><div class="cell class">オープン</div>
        <div class="cell weight">ハンデ</div>
        <div class="cell course"><span class="cap">コース：</span>1,600<span class="unit">メートル</span><span class="detail">（ダート・左）</span></div>
      </div></div>
      {link("accessO", "pw151ou1007209904011120991105Z/F1", "オッズ")}"""
        if header
        else ""
    )
    pay = '<li class="tierce"><div class="line"><div class="num">7-3-11</div><div class="yen">1,234,560円</div></div></li>'
    return f"""{head}<table><tbody>{body}</tbody></table><div class="refund_area">{pay}</div>"""


def trifecta_odds(horses: int = 12, out: int = 12) -> str:
    """3連単オッズ（馬番順）。1着ごとの枠に、2着ごとの表が並ぶ。倍率は「1着×100＋2着×10＋3着＋0.5」。out は取り消した馬。"""

    def cell(*combo: int) -> str:
        if len(set(combo)) < 3:
            return ""  # 同じ馬の組は空
        if out in combo:
            return "取消"
        a, b, c = combo
        odds = f"{a * 100 + b * 10 + c + 0.5:.1f}"
        return f'<strong class="red">{odds}</strong>' if a == 1 else odds

    def table(a: int, b: int) -> str:
        rows = "".join(f'<tr><th scope="row">{c}</th><td>{cell(a, b, c)}</td></tr>' for c in range(1, horses + 1))
        places = "".join(
            f'<div class="p_line"><div class="inner"><div class="cap"><span>{place}着</span></div>'
            f'<div class="num">{n}</div></div></div>'
            for place, n in ((1, a), (2, b))
        )
        return f'<li>{places}<table class="basic narrow-xy tan3"><tbody>{rows}</tbody></table></li>'

    units = "".join(
        f'<div class="tan3_unit"><h4><span class="num">{a}</span></h4><ul class="tan3_list">'
        + "".join(table(a, b) for b in range(1, horses + 1) if b != a)
        + "</ul></div>"
        for a in range(1, horses + 1)
    )
    return f"""<div class="refresh_line"><div class="cell time"><strong>12時46分現在オッズ</strong></div></div>
      <div id="odds_list">{units}</div>"""


PAGES = {
    "trifecta_odds": trifecta_odds(),
    "card": card(),
    "card_unnumbered": card(numbered=False),
    "horse": horse(),
    "jockey": jockey(),
    "graded": graded(),
    "result": result(),
    "odds": odds(),
    "odds_none": "<p>今週のオッズは未発表です。</p>",
    "win5": win5([15, 12, 6, 10, 8], "15-12-6-10-8 払戻金 3,271,750 円"),
    "win5_before": win5(None, "払戻金"),
    "meetings": meetings(),
    "race_list": race_list(),
    "past_search": past_search(),
    "past_month": past_month(),
    "past_day5": past_day("5"),
    "past_day6": past_day("6"),
    "past_result": past_result(),
    "past_result_bare": past_result(header=False),
}
