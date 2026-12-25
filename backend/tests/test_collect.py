import pages
import pytest
from app.collector import build, markdown, markdown_parser
from app.collector import parse as P
from app.scoring.engine import score_race
from helpers import mk_j
from pages import link


class FakeClient:
    """通信せず、架空のページだけを返す。"""

    def __init__(self, html, card="card"):
        self.html, self.card = html, card

    def get(self, path, cname, max_age):
        if cname.startswith("pw01dde"):
            return self.html(self.card)
        if cname.startswith("pw01dud"):
            return self.html("horse")
        if cname.startswith("pw04kmk"):
            return self.html("jockey")
        if cname.startswith("pw04kjs"):
            return self.html("graded")
        raise RuntimeError("ページがありません")


def test_lists(html):
    meetings = P.parse_meetings(html("meetings"))
    assert len(meetings) == 6 and meetings[0]["venue"] == "中山" and meetings[0]["date"] == "2099-06-06"
    races = P.parse_race_list(html("race_list"))
    assert [race["number"] for race in races] == list(range(1, 13))


def test_meeting_with_numbered_badge():
    """馬番が決まると、リンクの中に「馬番確定」が付く。"""
    page = link("accessD", "pw01drl00062099040120990606/AA", '4回中山1日<span class="umaban">馬番確定</span>')
    meeting = {
        "cname": "pw01drl00062099040120990606/AA",
        "label": "4回中山1日",
        "date": "2099-06-06",
        "venue": "中山",
    }
    assert P.parse_meetings(page) == [meeting]


def test_card(html):
    card = P.parse_card(html("card"))
    assert (card.name, card.date, card.venue, card.number) == ("架空カップ", "2099-06-06", "中京", 11)
    assert (card.surface, card.distance, card.direction, card.grade) == ("ダート", 1800, "左", "GI")
    first = card.entries[0]
    assert (first.umaban, first.waku, first.sex, first.age, first.weight) == (1, 1, "牡", 4, 57.0)
    assert (first.sire, first.damsire) == ("カクウノチチ", "カクウノソフ")
    assert card.entries[3].cancelled
    # 調教師は所属（美浦・栗東）も残す。載っていなければ「未取得」
    assert (first.trainer, card.entries[1].trainer) == ("架空 一郎（栗東）", "未取得")


def test_margin_in_parentheses_is_seconds(html):
    """括弧内は着差の秒。1着のときは、2着との差になる。"""
    lost, won = P.parse_card(html("card")).entries[0].past
    assert (lost.margin, lost.runner_up_gap, lost.grade, lost.corner4) == (0.6, None, "GIII", 8)
    assert (won.margin, won.runner_up_gap) == (0.0, 0.1)
    # 上がり3Fは秒。載っていなければ None（0で埋めない）
    assert (lost.last3f, won.last3f) == (36.4, None)
    # 障害レースは「1F」（最後の1ハロン）を出す。上がり3Fではないので読まない
    jump = P.parse_card(html("card").replace("3F 36.4", "1F 13.0")).entries[0].past[0]
    assert jump.last3f is None


def test_result_seconds(html):
    result = P.parse_result(html("result"))
    assert (result.best, result.second, result.grade) == (109.6, 109.8, "GIII")
    assert result.rows["ヤマノ"]["seconds"] == 110.1
    assert (result.rows["ソラノ"]["last3f"], result.rows["ヤマノ"]["last3f"]) == (35.8, None)


def test_jockey(html):
    rate, graded_link = P.parse_jockey(html("jockey"))
    assert rate == 9.6 and graded_link == "pw04kjs000001/02"
    assert P.parse_graded(html("graded"), 2099) == 1 and P.parse_graded(html("graded"), 2098) == 2


def test_unnumbered_card_is_refused(html):
    with pytest.raises(ValueError, match="馬番"):
        build.collect_race(FakeClient(html, "card_unnumbered"), "pw01dde")


@pytest.mark.parametrize("mark", ["取消", "除外"])
def test_scratched_after_numbering_is_not_unnumbered(html, mark):
    """馬番が決まった後に取り消すと、馬番の欄が「取消」になる。その馬だけを外し、番号は推測しない。"""
    client = FakeClient(lambda name: pages.card(scratched=mark) if name == "card" else html(name))
    race = build.collect_race(client, "pw01dde")
    assert [r.umaban for r in race.runners] == [1, 2, 4]
    assert "テストホース3: 取消・除外（馬番の表示なし）" in race.notes


def test_lifetime_records_exclude_cancelled_and_other_surfaces(html):
    race = build.collect_race(FakeClient(html), "pw01dde")
    runner = race.runners[0]
    assert (runner.going_record.starts, runner.going_record.first) == (2, 1)
    assert (runner.course_record.starts, runner.course_record.second) == (1, 1)
    assert runner.distance_record.starts == 2
    assert runner.prev_body_diff == 4 and runner.jockey_rate == 9.6 and runner.jockey_graded_wins == 1


def test_last3f_and_trainer_reach_the_race(html):
    """出馬表にない過去走の上がり3Fは、もう開いているレース結果のページから取る。通信は増やさない。"""
    sde = "pw01sde1007209904010120990301/01"
    horse = html("horse").replace('<a href="#">3歳1勝クラス</a>', link("accessS", sde, "3歳1勝クラス"), 1)
    result = html("result").replace("ソラノ", "テストホース1")
    asked = []

    class Client(FakeClient):
        def get(self, path, cname, max_age):
            asked.append(cname)
            if cname == sde:
                return result
            return horse if cname.startswith("pw01dud") else super().get(path, cname, max_age)

    race = build.collect_race(Client(html), "pw01dde")
    runner = race.runners[0]
    assert runner.trainer == "架空 一郎（栗東）" and race.runners[1].trainer == "未取得"
    assert [x.last3f for x in runner.recent[:3]] == [36.4, None, 35.8]
    assert asked.count(sde) == 1
    # 障害レースの結果のページの「上がり」は3Fではないので使わない
    jumped = Client(html)
    horse = horse.replace("ダ1800", "障芝2850", 1).replace("ダ1800", "障芝2850", 1).replace("ダ1800", "障芝2850", 1)
    assert build.collect_race(jumped, "pw01dde").runners[0].recent[2].last3f is None
    # 採点の材料（Markdown）は変えない
    assert "調教師" not in markdown.render(race) and "35.8" not in markdown.render(race)


def test_going_change_recounts(html):
    race = build.collect_race(FakeClient(html), "pw01dde")
    race.going = "稍重"
    build.apply_records(race)
    assert (race.runners[0].going_record.starts, race.runners[0].going_record.second) == (1, 1)


def test_markdown_roundtrip_gives_same_scores(html):
    race = build.collect_race(FakeClient(html), "pw01dde")
    text = markdown.render(race)
    assert markdown_parser.validate(text) == [] and "人気" not in text and "オッズ" not in text
    restored = markdown_parser.parse(text)
    assert restored.key == race.key
    judgments = [mk_j(runner.umaban) for runner in race.active]
    original_scores = [(x.umaban, x.total) for x in score_race(race, judgments)]
    assert [(x.umaban, x.total) for x in score_race(restored, judgments)] == original_scores


@pytest.mark.parametrize(
    "old,new,message",
    [
        ("## 2. 出走馬別データ", "## x", "見出し"),
        ("【2】", "【1】", "重複"),
        ("出走頭数：4", "出走頭数：5", "合いません"),
        ("+0.6秒", "1/2馬身", "馬身"),
        ("- 出典", "- 単勝オッズ 3.5\n- 出典", "人気"),
    ],
)
def test_bad_markdown_is_rejected(html, old, new, message):
    text = markdown.render(build.collect_race(FakeClient(html), "pw01dde"))
    with pytest.raises(ValueError, match=message):
        markdown_parser.parse(text.replace(old, new))
