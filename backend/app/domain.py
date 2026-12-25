"""レースの正規データ。人気・オッズの欄は意図的に持たない（採点の前に見ないため）。"""

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Run(Strict):
    date: str
    venue: str
    surface: str  # 芝 / ダート / 障害
    distance: int | None = None
    going: str = ""
    race_name: str = ""
    grade: str = ""  # GI GII GIII L OP または空
    class_name: str = ""
    field_size: int | None = None
    umaban: int | None = None
    place: str = ""  # "1", "中止" など
    margin: float | None = None  # 勝ち馬との差（秒）。1着は0
    runner_up_gap: float | None = None  # 1着のときの2着との差
    corner4: int | None = None
    jockey: str = ""
    body_weight: int | None = None
    last3f: float | None = None  # 上がり3F（秒）。荒れるレースを選ぶ材料だけに使い、採点の材料には入れない

    @property
    def place_no(self) -> int | None:
        return int(self.place) if self.place.isdigit() else None

    @property
    def started(self) -> bool:
        return not any(x in self.place for x in ("取消", "除外"))


class Record(Strict):
    first: int = 0
    second: int = 0
    third: int = 0
    other: int = 0

    @property
    def starts(self) -> int:
        return self.first + self.second + self.third + self.other


class Runner(Strict):
    umaban: int
    waku: int | None = None
    name: str
    sex: str  # 牡 牝 セン
    age: int
    weight: float | None = None
    sire: str = "未取得"
    damsire: str = "未取得"
    jockey: str = "未取得"
    jockey_rate: float | None = None  # %
    jockey_graded_wins: int | None = None
    trainer: str = "未取得"  # 例：架空 一郎（栗東）。荒れるレースを選ぶ材料だけに使い、採点の材料には入れない
    prev_jockey: str | None = None
    prev_jockey_rate: float | None = None
    interval_days: int | None = None
    prev_body_weight: int | None = None
    prev_body_diff: int | None = None
    going_record: Record | None = None
    course_record: Record | None = None
    distance_record: Record | None = None
    neighbor_note: str = ""
    recent: list[Run] = Field(default_factory=list)  # 新しい順、最大5
    career: list[Run] = Field(default_factory=list)
    grade_runs: list[Run] = Field(default_factory=list)  # L以上・OPで0.5秒差以内
    grade_complete: bool = True
    cancelled: bool = False


class Race(Strict):
    name: str
    date: str  # YYYY-MM-DD
    venue: str
    number: int
    meeting_no: int | None = None  # N回
    meeting_day: int | None = None  # N日目
    surface: str
    distance: int
    direction: str = ""  # 右 左 直線
    class_name: str = ""
    grade: str = ""
    weight_rule: str = "未取得"
    going: str = "良"
    going_assumed: bool = True
    weather: str = ""  # 馬場と一緒に読んだ天候。画面に出すだけで、採点とAIへの依頼には使わない
    start_time: str = ""
    source_url: str = ""
    notes: list[str] = Field(default_factory=list)
    runners: list[Runner]

    @property
    def key(self) -> str:
        return f"{self.date.replace('-', '')}_{self.venue}{self.number}R"

    @property
    def file_path(self) -> str:
        """出馬表フォルダの中での保存先。例: 20261206/中京/11R.md"""
        return f"{self.date.replace('-', '')}/{self.venue}/{self.number:02}R.md"

    @property
    def is_debut(self) -> bool:
        return "新馬" in self.class_name or "メイクデビュー" in self.name or "新馬" in self.name

    @property
    def active(self) -> list[Runner]:
        return [r for r in self.runners if not r.cancelled]
