"""テスト用のデータを作る関数。"""

from app.domain import Race, Record, Run, Runner
from app.scoring.engine import Judgment


def mk_runner(n, **k):
    return Runner(
        **{
            "umaban": n,
            "waku": min(8, (n + 1) // 2),
            "name": f"馬{n}",
            "sex": "牡",
            "age": 4,
            "weight": 57.0,
            "jockey": f"騎手{n}",
            "jockey_rate": 10.0,
            "jockey_graded_wins": 0,
            "going_record": Record(first=1, other=2),
            "course_record": Record(first=1, other=2),
            "distance_record": Record(first=1, other=2),
            **k,
        }
    )


def mk_race(runners, **k):
    return Race(
        **{
            "name": "試験",
            "date": "2026-12-06",
            "venue": "中京",
            "number": 11,
            "surface": "ダート",
            "distance": 1800,
            "meeting_day": 2,
            "direction": "左",
            "weight_rule": "定量",
            "class_name": "2勝クラス",
            "runners": runners,
            **k,
        }
    )


def mk_j(n, total=20):
    q = total / 4
    return Judgment(umaban=n, going=q, course=q, distance=q, pedigree=q, pedigree_estimated=False)


def mk_run(**k):
    return Run(**{"date": "2026-11-01", "venue": "中京", "surface": "ダート", "distance": 1800, **k})


def answer(race):
    return {
        "horses": [
            {
                "umaban": r.umaban,
                "going": 9 - r.umaban / 2,
                "course": 9 - r.umaban / 2,
                "distance": 9 - r.umaban / 2,
                "pedigree": 9 - r.umaban / 2,
                "pedigree_estimated": False,
                "reason": "",
            }
            for r in race.active
        ]
    }


def up(c, **k):
    c.post(
        "/api/ai/beat", json={"providers": {"claude": "", "chatgpt": "", "gemini": "未ログイン"}, "paid_key": True, **k}
    )


# 予想に使えるプロンプトの最小の形（見出しと4項目だけ）
PROMPT = """# 役割
架空の試験用プロンプト。

# A. 採点
## A-1. 4項目
- 馬場・コース・距離・血統を0〜10点で採点する

# B. 採点の後
## B-3. 波乱度
低・中・高・非常に高い

# D. 説明文
印の根拠を書く。
"""


# テストの標準のファイル（conftest が PROMPT_DIR に置く）。取り込んだ版と区別できるよう、中身を少し変える
STANDARD = PROMPT.replace("架空の試験用プロンプト。", "架空の標準プロンプト。")
