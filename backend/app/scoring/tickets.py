"""個別の買い目を、マークカードで買いやすい形（通常・ボックス・ながし・フォーメーション）にまとめる。

買う組は変えない。まとめた形が作る組は、元の組とちょうど同じになる（足しも減らしもしない）。
同じ券種の買い目は、ラベルをまたいでまとめる。
"""

from functools import lru_cache
from itertools import product

from pydantic import Field

from app.domain import Strict
from app.scoring.daybets import ORDERED

SIZE = {"単勝": 1, "複勝": 1, "ワイド": 2, "枠連": 2, "馬連": 2, "馬単": 2, "3連複": 3, "3連単": 3}


class Ticket(Strict):
    type: str
    # 通常・ボックス・フォーメーション、または「1着ながし」「軸1頭ながし」のような …ながし（_name を参照）
    form: str = Field(pattern=r"^(通常|ボックス|フォーメーション|\S*ながし)$")
    label: str  # 例：「軸 1 ／ 相手 2,3,4」「1着 1 ／ 2着 2,3 ／ 3着 2,3,4」
    columns: list[list[int]]
    points: int


def _expand(kind: str, cols: list[set[int]]) -> set[tuple[int, ...]]:
    """列の組から、実際に買う組を作る。同じ番号を2回使う組は作らない。"""
    out = set()
    for c in product(*cols):
        if len(set(c)) != len(c):
            continue
        out.add(c if kind in ORDERED else tuple(sorted(c)))
    return out


def _grow(kind: str, seed: tuple[int, ...], left: set[tuple[int, ...]], pool: list[int]) -> list[set[int]]:
    """seed から列を1頭ずつ広げる。作る組が、まだ買っていない組の中に収まる間だけ広げる。"""
    cols = [{u} for u in seed]
    while True:
        best, gain = None, len(_expand(kind, cols))
        trials = [[c | {u} if j == i else c for j, c in enumerate(cols)] for i, u in product(range(len(cols)), pool)]
        # 2つの列を同時にそろえる（例：2→3→1 と 3→2→1 を 2,3→2,3→1 にする）
        trials += [
            [c | cols[j] if k == i else c | cols[i] if k == j else c for k, c in enumerate(cols)]
            for i, j in product(range(len(cols)), repeat=2)
            if i < j
        ]
        for trial in trials:
            made = _expand(kind, trial)
            if made <= left and len(made) > gain:
                best, gain = trial, len(made)
        if best is None:
            break
        cols = best
    return _tidy(kind, cols)


def _tidy(kind: str, cols: list[set[int]]) -> list[set[int]]:
    """作る組を変えずに、ボックス・流しとして書けるなら、その列に直す。書けなければそのまま。"""
    made = _expand(kind, cols)
    if len(made) < 2:
        return cols
    k = len(cols)
    every = set().union(*cols)
    shapes = [[every] * k]
    if kind not in ORDERED:
        axes = sorted(u for u in every if all(u in c for c in made))
        for n in range(1, min(len(axes), k - 1) + 1):
            rest = every - set(axes[:n])
            shapes.append([{u} for u in axes[:n]] + [rest] * (k - n))
    for shape in shapes:
        if _expand(kind, shape) == made:
            return [set(c) for c in shape]
    # 2つの列が同じになるなら、そろえる。軸の馬は相手の列に入れない
    for i, j in product(range(k), repeat=2):
        axis = {u for m, c in enumerate(cols) if m != i and len(c) == 1 for u in c}
        add = cols[j] - cols[i] - axis
        if i != j and add:
            trial = [c | add if m == i else c for m, c in enumerate(cols)]
            if trial[i] == cols[j] and _expand(kind, trial) == made:
                cols = trial
    return cols


def _nums(s: set[int] | list[int]) -> str:
    return ",".join(map(str, sorted(s)))


def _name(kind: str, cols: list[list[int]], points: int) -> tuple[str, str]:
    """（形, 書き方）。JRAのマークカードの呼び方に合わせる。

    形：通常／ボックス／ながし（馬連・ワイド・枠連）／軸1頭ながし・軸2頭ながし（3連複）／
        1着ながし・2着ながし・1・2着ながし など（馬単・3連単）／フォーメーション
    """
    sets = [set(c) for c in cols]
    if len(cols) == 1 or points == 1:
        sep = "→" if kind in ORDERED else "-"
        return "通常", sep.join(_nums(c) for c in cols)
    if all(s == sets[0] for s in sets):
        return "ボックス", _nums(sets[0])
    if kind in ORDERED:
        place = ["1着", "2着", "3着"]
        fixed = [i for i, s in enumerate(sets) if len(s) == 1]
        rest = [s for i, s in enumerate(sets) if i not in fixed]
        axis = set().union(*(sets[i] for i in fixed))
        if fixed and rest and all(s == rest[0] for s in rest) and not axis & rest[0]:
            form = "・".join(str(i + 1) for i in fixed) + "着"  # 1着・2着・1・2着 など
            if len(fixed) == 1:
                return f"{form}ながし", f"軸 {_nums(axis)} ／ 相手 {_nums(rest[0])}"
            where = " ／ ".join(f"{place[i]} {_nums(sets[i])}" for i in fixed)
            return f"{form}ながし", f"{where} ／ 相手 {_nums(rest[0])}"
        return "フォーメーション", " ／ ".join(f"{place[i]} {_nums(c)}" for i, c in enumerate(cols))
    ones = [s for s in sets if len(s) == 1]
    rest = [s for s in sets if len(s) > 1]
    axis = set().union(*ones) if ones else set()
    if ones and rest and len(axis) == len(ones) and all(s == rest[0] for s in rest) and not axis & rest[0]:
        form = "ながし" if len(cols) == 2 else f"軸{len(ones)}頭ながし"
        return form, f"軸 {_nums(axis)} ／ 相手 {_nums(rest[0])}"
    return "フォーメーション", " ／ ".join(f"{i + 1}頭目 {_nums(c)}" for i, c in enumerate(cols))


def tickets(lines: list[dict]) -> list[Ticket]:
    """lines: Line.model_dump() の並び。券種ごとに、少ない枚数で同じ組を買える形にまとめる。"""
    combos: dict[str, dict[tuple[int, ...], None]] = {}  # 出た順を保ち、重なりを除く
    for x in lines:
        combos.setdefault(x["type"], {}).update(dict.fromkeys(map(tuple, x["combos"])))
    # 覚えた答えを呼び出し側が書き換えても影響しないよう、写しを返す
    return [t.model_copy(deep=True) for kind, todo in combos.items() for t in _pack(kind, tuple(todo))]


@lru_cache(maxsize=2048)
def _pack(kind: str, todo: tuple[tuple[int, ...], ...]) -> tuple[Ticket, ...]:
    """1つの券種の組をまとめる。計算が重く、画面は同じ買い目を何度も読むので、答えを覚えておく。"""
    if SIZE.get(kind) == 1:
        nums = sorted({c[0] for c in todo})
        return (Ticket(type=kind, form="通常", label=_nums(nums), columns=[nums], points=len(nums)),)
    out: list[Ticket] = []
    left = set(todo)
    pool = sorted({u for c in todo for u in c})
    while left:
        # 残りの組のどれから広げると、いちばん多くまとめられるか。同じなら先に出た組を使う
        cols, made = [], set()
        for seed in todo:
            if seed not in left:
                continue
            if len(set(seed)) != len(seed):  # 枠連のゾロ目（同じ枠の組）は、通常で買う
                trial, got = [{u} for u in seed], {seed}
            else:
                trial = _grow(kind, seed, left, pool)
                got = _expand(kind, trial)
            if len(got) > len(made):
                cols, made = trial, got
        left -= made
        columns = [sorted(c) for c in cols]
        form, label = _name(kind, columns, len(made))
        out.append(Ticket(type=kind, form=form, label=label, columns=columns, points=len(made)))
    return tuple(out)
