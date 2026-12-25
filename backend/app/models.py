import os
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Text, create_engine, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

engine = create_engine(os.getenv("DATABASE_URL", "sqlite://"), pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
J = JSON().with_variant(JSONB, "postgresql")


def now():
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class RaceRow(Base):
    __tablename__ = "races"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    date: Mapped[str] = mapped_column(index=True)
    data: Mapped[dict] = mapped_column(J)
    markdown: Mapped[str] = mapped_column(Text)
    cname: Mapped[str] = mapped_column(default="")
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id"), index=True)
    # ここから frozen：保存後は変更できない
    race_data: Mapped[dict] = mapped_column(J)
    judgments: Mapped[list] = mapped_column(J)
    scored: Mapped[list] = mapped_column(J)
    prompt_hash: Mapped[str]
    model: Mapped[str]
    input_text: Mapped[str] = mapped_column(Text)
    usage: Mapped[dict] = mapped_column(J)
    provider: Mapped[str] = mapped_column(default="claude")
    # 採点に使ったプロンプトの版（ADR 0009）。この仕組みより前の採点と、標準のファイルで採点したものは None
    prompt_id: Mapped[int | None] = mapped_column(ForeignKey("prompts.id"))
    # ここまで
    popularity: Mapped[dict | None] = mapped_column(J)
    cancelled: Mapped[list] = mapped_column(J, default=list)
    plan: Mapped[dict | None] = mapped_column(J)
    volatility: Mapped[dict | None] = mapped_column(J)
    explanation: Mapped[str] = mapped_column(Text, default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


FROZEN = (
    "race_id",
    "race_data",
    "judgments",
    "scored",
    "prompt_hash",
    "model",
    "input_text",
    "usage",
    "provider",
    "prompt_id",
)


@event.listens_for(Prediction, "before_update")
def _freeze(_, __, p):
    st = inspect(p)
    for k in FROZEN:
        if st.attrs[k].history.has_changes():
            raise ValueError(f"確定した採点は変更できません: {k}")


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict] = mapped_column(J)
    status: Mapped[str] = mapped_column(default="待ち", index=True)
    progress: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # 最後に状態や進み具合が変わった日時。PostgreSQLでは、トリガーでも付ける（0007）
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class AiDisconnected(Base):
    """利用者が接続を解除したAI（ADR 0025）。行があれば、このアプリでは使わない。"""

    __tablename__ = "ai_disconnected"
    provider: Mapped[str] = mapped_column(primary_key=True)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ResultRow(Base):
    __tablename__ = "results"
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id"), primary_key=True)
    outcome: Mapped[dict] = mapped_column(J)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id"))
    actual_stake: Mapped[int] = mapped_column(default=0)
    actual_payout: Mapped[int] = mapped_column(default=0)
    actual_refund: Mapped[int] = mapped_column(default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    payouts: Mapped[dict] = mapped_column(J, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OddsRow(Base):
    __tablename__ = "odds"
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id"), primary_key=True)
    win: Mapped[dict] = mapped_column(J)
    cancelled: Mapped[list] = mapped_column(J)
    # 同じページの当日の馬体重 {"馬番": [体重, 増減]}。発表前の馬は入らない。None は読む前のオッズ。
    # 荒れるレースを選ぶ材料だけに使い、採点には渡さない（ADR 0008）
    body: Mapped[dict | None] = mapped_column(J)
    fetched: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TicketOdds(Base):
    """確定した買い目のオッズ（ADR 0028）。画面に出すだけで、採点・買い目・AIへの依頼には使わない。"""

    __tablename__ = "ticket_odds"
    plan_id: Mapped[int] = mapped_column(ForeignKey("day_plans.id"), primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id"), primary_key=True)
    odds: Mapped[dict] = mapped_column(J)  # 買った3連単の組だけ {"1-4-5": 倍率}。読めなかった組は None
    as_of: Mapped[str] = mapped_column(default="")  # JRAのページの「12時46分現在オッズ」
    fetched: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PromptRow(Base):
    """プロンプトの版。正本はDB（ADR 0009）。採点に印（hash・id）が残るので、中身は変えない。"""

    __tablename__ = "prompts"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(default="予想")  # 何に使うか。「予想」「レース選び」「動画」
    version: Mapped[int]  # メインバージョン。種類ごとの通し番号（1, 2, 3 …）
    minor: Mapped[int] = mapped_column(default=0)  # マイナーバージョン。0 はメイン（ADR 0019）
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("prompts.id"))  # 元にした版
    reason: Mapped[str] = mapped_column(Text, default="")  # この版を作った理由
    name: Mapped[str]
    text: Mapped[str] = mapped_column(Text)
    hash: Mapped[str]
    note: Mapped[str] = mapped_column(Text, default="")  # AIでまとめたときの、変えた点と省いたもの
    active: Mapped[bool] = mapped_column(default=False)
    challenger: Mapped[bool] = mapped_column(default=False)  # レース選びで、今の版と並べて試す版か（ADR 0010・0016）
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    @property
    def label(self) -> str:
        """画面に出す番号。v7 か v7.1。"""
        return f"v{self.version}.{self.minor}" if self.minor else f"v{self.version}"


PROMPT_FROZEN = ("kind", "version", "minor", "name", "text", "hash")


@event.listens_for(PromptRow, "before_update")
def _freeze_prompt(_, __, row):
    """版の中身は変えない（採点に識別が残るため）。変えてよいのは、使うかどうかと元の版・理由・説明だけ。"""
    st = inspect(row)
    for k in PROMPT_FROZEN:
        if st.attrs[k].history.has_changes():
            raise ValueError(f"保存したプロンプトの版は変更できません: {k}")


class DayRow(Base):
    __tablename__ = "days"
    date: Mapped[str] = mapped_column(primary_key=True)
    win5: Mapped[dict | None] = mapped_column(J)


class DayPlan(Base):
    __tablename__ = "day_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[str] = mapped_column(index=True)
    config: Mapped[dict] = mapped_column(J)
    stage: Mapped[str]
    message: Mapped[str] = mapped_column(Text, default="")
    locked: Mapped[dict | None] = mapped_column(J)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PickRow(Base):
    """荒れるレースを選んだ記録（ADR 0008）。版ごとに結果と比べるため、保存後は変えない。"""

    __tablename__ = "race_picks"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[str] = mapped_column(index=True)
    provider: Mapped[str]
    prompt_name: Mapped[str]  # 選び方の版（ファイル名）
    prompt_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="本命")  # 本命（今の版）か挑戦（試す版）か（ADR 0010）
    model: Mapped[str] = mapped_column(default="")
    # [{race_id, key, score, picked, reason, longshots}]。選ばなかったレースも残す
    items: Mapped[list] = mapped_column(J)
    summary: Mapped[str] = mapped_column(Text, default="")
    input_text: Mapped[str] = mapped_column(Text)  # AIに渡した人気・オッズを含むデータ
    usage: Mapped[dict] = mapped_column(J, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


@event.listens_for(PickRow, "before_update")
def _freeze_pick(_, __, row):
    st = inspect(row)
    changed = [attr.key for attr in st.attrs if attr.history.has_changes()]
    if changed:
        raise ValueError(f"選んだ記録は変更できません: {changed[0]}")


class VideoRow(Base):
    """1日の予想を解説する動画（ADR 0011）。台本はAI、数字と音声と組み立てはプログラム。"""

    __tablename__ = "videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("day_plans.id"), index=True)
    provider: Mapped[str]
    results: Mapped[bool] = mapped_column(default=False)  # 予想と結果の動画か（作り始めたときに決める）
    # 答え合わせと反省の動画だけ：頼んだときの成績と反省の写し（ADR 0017）。後で反省が増えても、場面は変わらない
    review: Mapped[dict | None] = mapped_column(J)
    model: Mapped[str] = mapped_column(default="")
    # {title, order, scenes: {場面id: [セリフ]}}。届く前は None
    # 画面で直したとき（ADR 0022）は、original（AIが書いた台本）と、pending（動画をまだ作り直していない）も入る
    script: Mapped[dict | None] = mapped_column(J)
    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")  # YouTube の説明欄
    file: Mapped[str] = mapped_column(default="")  # 動画のファイル名（VIDEO_DIR の中）
    duration: Mapped[float | None]
    # できた動画に使ったレイアウトの写し {name, settings}（ADR 0021）。この仕組みより前の動画は None
    layout: Mapped[dict | None] = mapped_column(J)
    usage: Mapped[dict] = mapped_column(J, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    @property
    def kind(self) -> str:
        """動画の種類の名前。画面・説明欄・YouTube の基本タイトルで使う。"""
        if self.review:
            return "答え合わせと反省"
        return "予想と結果" if self.results else "予想"


class VideoReading(Base):
    """言葉の読み方（ADR 0021）。動画を読み上げるときだけ使う。"""

    __tablename__ = "video_readings"
    id: Mapped[int] = mapped_column(primary_key=True)
    word: Mapped[str] = mapped_column(unique=True)
    reading: Mapped[str]  # カタカナ
    accent: Mapped[int | None]  # 声が下がる所（0は下がらない）。None は VOICEVOX に任せる（ADR 0027）
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class VideoLayout(Base):
    """動画のレイアウト（ADR 0021）。active が1つもなければ「標準」を使う。"""

    __tablename__ = "video_layouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    settings: Mapped[dict] = mapped_column(J)  # video.layout.Layout の中身
    active: Mapped[bool] = mapped_column(default=False)
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class VideoSound(Base):
    """動画の声と BGM の調整（ADR 0023）。1行だけ使う。行がなければ「標準」。"""

    __tablename__ = "video_sound"
    id: Mapped[int] = mapped_column(primary_key=True)
    settings: Mapped[dict] = mapped_column(J)  # video.sound.Sound の中身
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class YoutubeSettings(Base):
    """YouTube へ上げるときの決まり（ADR 0012）。1行だけ使う。秘密の値（トークン）はここに置かない。"""

    __tablename__ = "youtube_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[str] = mapped_column(default="")  # 上げてよいチャンネル。違うチャンネルには上げない
    title_template: Mapped[str] = mapped_column(Text, default="{title}")  # 基本タイトル。{title} {date} {kind}
    tags: Mapped[list] = mapped_column(J, default=list)
    privacy: Mapped[str] = mapped_column(default="private")  # 既定の公開範囲
    category: Mapped[str] = mapped_column(default="17")  # スポーツ
    playlists: Mapped[list] = mapped_column(J, default=list)  # [{id, title}]。チャンネルから読み込む
    playlist_prediction: Mapped[str] = mapped_column(default="")  # 予想の動画を入れる再生リスト
    playlist_results: Mapped[str] = mapped_column(
        default=""
    )  # 結果の入った動画（予想と結果、答え合わせと反省）を入れる再生リスト
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class YoutubeUpload(Base):
    """YouTube へ上げた記録（ADR 0012）。利用者が押したときだけ作る。"""

    __tablename__ = "youtube_uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), index=True)
    channel_id: Mapped[str]
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(J, default=list)
    privacy: Mapped[str]
    category: Mapped[str] = mapped_column(default="17")
    playlist_id: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="待ち")  # 待ち／上げています／完了／失敗
    youtube_id: Mapped[str] = mapped_column(default="")
    note: Mapped[str] = mapped_column(Text, default="")  # 失敗の理由、再生リストに入れられなかったときの説明
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PastRace(Base):
    """過去のレースの条件・着順・人気・払戻（ADR 0007）。分析だけに使い、採点とAIへの依頼には渡さない。"""

    __tablename__ = "past_races"
    key: Mapped[str] = mapped_column(primary_key=True)  # 例: 20160619_東京10R
    date: Mapped[str] = mapped_column(index=True)
    venue: Mapped[str]
    number: Mapped[int]
    cname: Mapped[str]
    data: Mapped[dict] = mapped_column(J)  # parse_past_race の結果
    trifecta: Mapped[int | None]  # 3連単の払戻（100円あたり）。読めなければ None
    odds: Mapped[dict | None] = mapped_column(J)  # 最終の単勝オッズ {馬番: 倍率}。読んでいなければ None
    fetched: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PastMonth(Base):
    """月ごとの取り終わり。cname は、たどったページのリンクから覚えたもの。"""

    __tablename__ = "past_months"
    ym: Mapped[str] = mapped_column(primary_key=True)  # 例: 2016-06
    cname: Mapped[str] = mapped_column(default="")
    races: Mapped[int] = mapped_column(default=0)
    done: Mapped[bool] = mapped_column(default=False)
    odds: Mapped[bool] = mapped_column(default=False)  # オッズまで読み終えたか
    details: Mapped[bool] = mapped_column(default=False)  # 馬名・タイムなど、走りの中身まで読み終えたか
    finished: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
