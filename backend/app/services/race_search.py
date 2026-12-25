"""レースの検索。年・月・開催日・会場・レース番号で絞り込む。出馬表と結果の画面で共通に使う。"""

import re
from collections.abc import Iterable
from typing import NamedTuple

PLACE = re.compile(r"(\d{4})(\d{2})(\d{2})_(.+?)(\d+)R")  # 例: 20261206_中京11R
SIZE = 50  # 1ページの件数


class Where(NamedTuple):
    """検索の条件。None は「すべて」。"""

    year: int | None = None
    month: int | None = None  # 年を選ばなければ、どの年のその月も
    date: str | None = None
    venue: str | None = None
    number: int | None = None


class Place(NamedTuple):
    key: str
    date: str
    venue: str
    number: int

    @property
    def year(self) -> int:
        return int(self.date[:4])

    @property
    def month(self) -> int:
        return int(self.date[5:7])


def place_of(key: str) -> Place | None:
    m = PLACE.fullmatch(key)
    return Place(key, f"{m[1]}-{m[2]}-{m[3]}", m[4], int(m[5])) if m else None


def search(keys: Iterable[str], where: Where, page: int) -> dict:
    """条件に合うレースのキーを、1ページ分だけ返す。新しい日から、競馬場ごとに番号順。

    選べる値（options）は、上の段の条件だけで狭める。自分の段では狭めないので、そのまま選び直せる。
    """
    places = [p for key in set(keys) if (p := place_of(key))]
    years = {p.year for p in places}
    places = [p for p in places if where.year in (None, p.year)]
    months = {p.month for p in places}
    places = [p for p in places if where.month in (None, p.month)]
    dates = {p.date for p in places}
    places = [p for p in places if where.date in (None, p.date)]
    venues = {p.venue for p in places}
    places = [p for p in places if where.venue in (None, p.venue)]
    numbers = {p.number for p in places}
    places = [p for p in places if where.number in (None, p.number)]

    places.sort(key=lambda p: (p.venue, p.number))
    places.sort(key=lambda p: p.date, reverse=True)
    page = min(page, max(1, -(-len(places) // SIZE)))
    return {
        "total": len(places),
        "page": page,
        "size": SIZE,
        "keys": [p.key for p in places[(page - 1) * SIZE : page * SIZE]],
        "options": {
            "years": sorted(years, reverse=True),
            "months": sorted(months),
            "dates": sorted(dates, reverse=True),
            "venues": sorted(venues),
            "numbers": sorted(numbers),
        },
    }
