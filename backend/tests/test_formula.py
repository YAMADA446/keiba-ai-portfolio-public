from app.scoring.formula import score_formula
from helpers import mk_race, mk_run, mk_runner


def test_points_match_js():
    r = mk_runner(
        1,
        recent=[
            mk_run(place="1", margin=0.0),
            mk_run(place="5", margin=0.2),
            mk_run(place="3", margin=0.9),
            mk_run(place="9", margin=1.0),
            mk_run(place="9", margin=2.0),
        ],
    )
    s = score_formula(mk_race([r]))[0]
    assert s.cells["馬場"].score == 6.6  # (10+8+7+5+3)/5
    assert s.cells["血統"].score == 6 and s.cells["展開枠"].score == 6


def test_limits():
    one = mk_runner(1, recent=[mk_run(place="1", margin=0.0)])
    none = mk_runner(2, recent=[mk_run(place="1", margin=0.0, surface="芝")])
    s = {x.umaban: x for x in score_formula(mk_race([one, none]))}
    assert s[1].cells["馬場"].score == 7 and s[2].cells["馬場"].score == 5 and s[2].cells["馬場"].estimated


def test_jockey_threshold_is_3pt():
    def f(rate, prev):
        return (
            score_formula(
                mk_race(
                    [
                        mk_runner(
                            1,
                            jockey_rate=rate,
                            prev_jockey_rate=prev,
                            recent=[mk_run(place="9", margin=2.0, jockey="別")],
                        )
                    ]
                )
            )[0]
            .cells["騎手"]
            .score
        )

    assert f(10, 8) == 4 and f(10, 6.9) == 5 and f(10, 13.1) == 3
