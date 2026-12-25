export type ProviderId = "claude" | "chatgpt" | "gemini";

export interface Provider {
  id: ProviderId;
  name: string;
  problem: string;
  paused: boolean;
  connected: boolean; // false は、利用者がこのアプリでの接続を解除したAI
}

/** 1レースの採点あたりのトークン（保存した予想の実績の平均） */
export interface ModelUsage {
  count: number;
  input: number;
  output: number;
  total: number;
}

export interface ModelInfo {
  id: string;
  name: string;
  note: string;
  recommended: boolean;
  usage: ModelUsage;
}

/** 予想に選べるモデル。ChatGPT はモデルを選ばない（一覧にない） */
export type ModelListing = Partial<Record<ProviderId, { recommended: string; models: ModelInfo[] }>>;

export interface AiStatus {
  alive: boolean;
  paid_key: boolean;
  max_usd: number;
  providers: Provider[];
}

export interface Job {
  id: number;
  kind: string;
  status: "待ち" | "処理中" | "完了" | "失敗" | "枠切れ";
  progress: string;
  error: string;
  created: string; // 登録した日時（ISO 8601）
  updated: string; // 最後に状態や進み具合が変わった日時
  payload: {
    provider?: ProviderId;
    race_id?: number;
    prediction_id?: number;
    date?: string | null;
    target?: PromptKind; // 直すプロンプトの種類
    month?: string; // 過去の結果（YYYY-MM）
    label?: string;
    paid_usd?: number;
  };
}

export type JobStatus = Job["status"];

/** 「処理の状況」の1ページ分 */
export interface JobPage {
  items: Job[];
  total: number;
  page: number;
  size: number;
  counts: Record<JobStatus, number>;
}

export interface RaceSummary {
  id: number;
  key: string;
  date: string;
  venue: string;
  number: number;
  name: string;
  start_time: string;
  runners: number;
  course: string;
  missing: number;
  predicted: boolean;
  confidence: string | null;
  has_result: boolean;
}

export interface Cell {
  score: number;
  estimated: boolean;
  note: string;
}

export interface Scored {
  umaban: number;
  name: string;
  cells: Record<string, Cell>;
  total: number;
  rank: number;
  style: string;
  reason: string;
}

export interface BetGroup {
  label: string;
  first: number[];
  second: number[];
  third: number[];
  points: number;
  amount: number;
}

export interface TrifectaPlan {
  confidence: string;
  confidence_reason: string;
  stars: { umaban: number; rank: number; popularity: number }[];
  thin_popular: number[];
  warnings: string[];
  groups: BetGroup[];
  points: number;
  amount: number;
  skip: boolean;
  skip_reason: string;
}

export interface Volatility {
  level: string;
  reasons: string[];
  favorite_concerns: string[];
  longshot_scenarios: string[];
  policy: string;
}

export interface Prediction {
  id: number;
  provider: ProviderId;
  scored: Scored[];
  marks: Record<string, number[]>;
  plan: TrifectaPlan;
  formula: { umaban: number; rank: number; total: number }[];
  formula_plan: TrifectaPlan;
  cancelled: number[];
  /** 馬番ごとの人気。採点の後に入る。まだなら空 */
  popularity: Record<string, number>;
  volatility: Volatility | null;
  explanation: string;
  /** AIが答えたモデルの名前 */
  model: string;
}

export interface RaceResult {
  outcome: { order: number[]; trifecta_payout: number; cancelled: number[] };
  actual_stake: number;
  actual_payout: number;
  actual_refund: number;
  note: string;
}

/** 前走までの1走 */
export interface CardRun {
  date: string;
  venue: string;
  surface: string;
  distance: number | null;
  going: string;
  race_name: string;
  place: string;
}

/** 出馬表の1頭。null は「未取得」 */
export interface CardRunner {
  umaban: number;
  waku: number | null;
  name: string;
  sex: string;
  age: number;
  weight: number | null;
  sire: string;
  damsire: string;
  jockey: string;
  jockey_rate: number | null;
  interval_days: number | null;
  prev_body_weight: number | null;
  recent: CardRun[];
  cancelled: boolean;
}

export interface RaceDetail {
  id: number;
  race: {
    name: string;
    date: string;
    venue: string;
    number: number;
    surface: string;
    distance: number;
    direction: string;
    class_name: string;
    weight_rule: string;
    going: string;
    going_assumed: boolean;
    start_time: string;
    runners: CardRunner[];
  };
  /** 同じ日・同じ競馬場の、前と次のレース */
  neighbors: Record<"previous" | "next", { id: number; number: number } | null>;
  markdown: string;
  prediction: Prediction | null;
  predictions: Partial<Record<ProviderId, Prediction>>;
  result: RaceResult | null;
}

export interface Money {
  stake: number;
  refund: number;
  payout: number;
  profit: number;
  roi: number | null;
}

export interface Totals extends Money {
  hits: number;
  races: number;
}

export interface MethodRow {
  id: string;
  name: string;
  races: number;
  honmei_win: number;
  honmei_place: number;
  unmarked: number;
  hits: number;
  bought: number;
  profit: number;
  roi: number | null;
}

export interface ReviewRow {
  id: number;
  key: string;
  date: string;
  venue: string;
  number: number;
  name: string;
  order: number[];
  payout100: number;
  note: string;
  ranks: (number | null)[] | null;
  proposed: Money | null;
  actual: Omit<Money, "profit" | "roi">;
}

export interface ShapeRow extends Totals {
  name: string;
  /** 1レースの点数の平均 */
  points: number | null;
  /** いちばん大きい払戻の1本を除いた回収率 */
  roi_without_best: number | null;
}

/** 3連単の買い目の形を、同じレースで比べた結果。どちらの期間も [今の形, 案] の順 */
export interface ShapeCompare {
  /** 案を決めた後の、最初の日 */
  since: string;
  after: ShapeRow[];
  before: ShapeRow[];
}

/** 確定した買い目の成績。見送ったレースは入らず、WIN5は入る */
export interface LockedResults {
  total: Money;
  /** 開催日の新しい順 */
  plans: {
    id: number;
    date: string;
    provider: ProviderId;
    types: string[];
    total: Money;
    /** まだ結果のない買い目の数 */
    waiting: number;
  }[];
}

/** メニューに出す件数。stopped は、24時間以内に失敗か枠切れで止まった仕事 */
export interface JobSummary {
  active: number;
  stopped: number;
}

/** 1つの開催日の収支と、その日までの累計 */
export interface TrendDay {
  date: string;
  stake: number;
  refund: number;
  payout: number;
  profit: number;
  cumulative: number;
  /** まだ結果のない買い目の数 */
  waiting: number;
}

/** 1年の収支（ADR 0026）。確定した買い目を、1月1日に0円から数え直す。動画の「◯年の収支」と同じ数え方 */
export interface Yearly {
  /** この年から数える */
  start: number;
  /** 新しい年から。結果がまだ1つもない年は入らない */
  years: (Money & {
    year: number;
    /** 数えた最後の開催日 */
    until: string;
    days: number;
    waiting: number;
  })[];
}

/** 収支の推移。全期間を、古い順に */
export interface Trend {
  locked: TrendDay[];
  actual: TrendDay[];
  proposed: TrendDay[];
}

export interface ReviewData {
  locked: LockedResults;
  shapes: ShapeCompare;
  rows: ReviewRow[];
  proposed: Totals;
  actual: Totals;
  compare: MethodRow[];
  compare_common: MethodRow[];
  common_races: number;
  accuracy: {
    races: number;
    honmei_win: number;
    honmei_place: number;
    unmarked: number;
    second_unmarked: number;
  };
}

export interface DayConfig {
  budget: number;
  spent: number;
  provider: ProviderId;
  /** 採点に使うモデル。空・null ならおすすめ（ChatGPT は既定） */
  model?: string | null;
  style: string;
  types: string[];
  /** 今のプロンプトで採点していないレースを、採点し直す */
  rescore: boolean;
}

export interface DayForm extends DayConfig {
  date: string;
}

export interface BetLine {
  type: string;
  label: string;
  combos: number[][];
}

/** 買いやすい形にまとめた買い目。作る組は、同じ券種の BetLine の組とちょうど同じ */
export interface BetTicket {
  type: string;
  /** マークカードの呼び方。「1着ながし」「軸1頭ながし」のような …ながし もある（backend の tickets._name） */
  form: "通常" | "ボックス" | "フォーメーション" | `${string}ながし`;
  /** 例：「軸 1 ／ 相手 2,3,4」「1着 1 ／ 2着 2,3 ／ 3着 2,3,4」 */
  label: string;
  columns: number[][];
  points: number;
}

export interface DayItem {
  id: number;
  venue: string;
  number: number;
  name: string;
  start_time: string;
  lines: BetLine[];
  tickets: BetTicket[];
  points: number;
  amount: number;
  confidence: string;
  honmei: string | null;
  skip: boolean;
  skip_reason: string;
  /** 穴狙いで、基本形だけになった理由。前の形の予想だけにある */
  note?: string;
  /** 3連単が10万円以上になる見込み（0〜1）。オッズの発表前は null。前に確定した買い目にはない */
  chance?: number | null;
  /** 買う組の予想配当（100円あたり）の最低と最高。買わないときは空 */
  expected?: number[];
}

export interface Win5 {
  legs: [string, number][];
  picks: number[][];
  points: number;
  amount: number;
  skip: boolean;
  skip_reason: string;
}

export interface DayPlanSummary {
  id: number;
  date: string;
  config: DayConfig;
  stage: string;
  locked: boolean;
}

export type StepState = "完了" | "進行中" | "次にすること" | "一部" | "停止" | "まだ" | "なし";

/** 開催日の進み具合（backend の services/progress.py） */
export interface DayProgress {
  date: string;
  when: "今日" | "次の開催日" | "直前の開催日";
  /** 見ている予想。まだなければ null */
  plan_id: number | null;
  steps: { label: string; state: StepState; detail: string }[];
  next: "predict" | "working" | "resume" | "lock" | "preview" | "wait" | "results" | "video" | "review";
  /** 動いているとき・止まったときの説明 */
  message: string;
  /** 最後の発走時刻。「16:25」の形 */
  last_start: string | null;
}

/** 結果の集まり具合。job は、最後に頼んだ「結果を集める」仕事 */
export interface ResultsStatus {
  date: string;
  today: boolean;
  races: number;
  results: number;
  job: { status: JobStatus; progress: string; error: string } | null;
}

export interface Settlement {
  total: Money;
  by_type: Record<string, Omit<Money, "profit" | "roi"> & { hits: number }>;
  win5: { hit: boolean; payout: number; winners: number[][] } | null;
  waiting: number;
}

/** 確定した買い目の、1レース分のオッズ（ADR 0028） */
export interface RaceTicketOdds {
  /** 「1-4-5」→ 倍率。読めなかった組は null */
  odds: Record<string, number | null>;
  /** JRAのページの「12時46分現在オッズ」 */
  as_of: string;
  fetched: string;
}

export interface TicketOdds {
  /** レースの id ごと */
  races: Record<string, RaceTicketOdds>;
  job: { status: JobStatus; progress: string; error: string } | null;
}

/** 発走前のレースの馬場。採点したときと違う馬場のレースの数（stale）も出す */
export interface GoingStatus {
  tracks: {
    venue: string;
    surface: string;
    going: string;
    /** true なら、まだ発表を読んでいない（仮に「良」としている） */
    assumed: boolean;
    /** 天候。読んでいなければ空 */
    weather: string;
    races: number;
  }[];
  stale: number;
  job: Pick<Job, "status" | "progress" | "error"> | null;
}

export interface DayPlan extends DayPlanSummary {
  message: string;
  missing: { label: string; error: string }[];
  bets: { items: DayItem[]; win5: Win5 | null; unit: number; total: number; left: number };
  settlement: Settlement | null;
  /** 確定した後は null */
  going: GoingStatus | null;
  /** 確定していなければ null */
  ticket_odds: TicketOdds | null;
}

export interface Options {
  types: string[];
  styles: { name: string; band: [number, number] }[];
}

/** 予想に使うプロンプトの版。正本はDB（ADR 0009）。id が null のものは標準のファイル（DBに版がないときだけ出る） */
export interface PromptInfo {
  id: number | null;
  kind: string;
  /** メインバージョン。種類ごとの通し番号。標準のファイルは null */
  version: number | null;
  /** マイナーバージョン。0 はメイン（ADR 0019） */
  minor: number;
  /** メインバージョンに昇格できるか */
  promotable: boolean;
  /** 元にした版の id */
  parent_id: number | null;
  /** この版を作った理由 */
  reason: string;
  name: string;
  hash: string;
  chars: number;
  created: string | null;
  active: boolean;
  /** レース選びで、今の版と並べて試す版か */
  challenger: boolean;
  /** AIで作ったときの、変えた点と省いたもの */
  note: string;
}

/** 答え合わせからAIで直すプロンプト（ADR 0016） */
export type RevisionTarget = "予想" | "レース選び";

/** プロンプトの種類。「動画」は解説動画の台本（ADR 0018） */
export type PromptKind = RevisionTarget | "動画";

export interface RevisionJob {
  id: number;
  status: JobStatus;
  error: string;
  /** null なら全期間 */
  date: string | null;
  summary: string;
  /** 根拠が足りず見送ったこと */
  held: string[];
  /** できた下書きの版。直す所がなければ null */
  draft_version: number | null;
}

/** 直すプロンプトごとの、最後の仕事 */
export type Revisions = Record<RevisionTarget, RevisionJob | null>;

/** 版の名前と番号（v7、v7.1） */
export interface PromptBrief {
  id: number;
  label: string;
  name: string;
}

export type EditTurn = { who: "user"; text: string } | { who: "ai"; questions: string[] };

/** 指示でプロンプトを直すやり取り（ADR 0019）。答えるたびに id が変わる */
export interface PromptTalk {
  id: number;
  status: JobStatus;
  error: string;
  provider: ProviderId;
  /** 直す土台の版 */
  base: PromptBrief | null;
  turns: EditTurn[];
  /** 答えを待っている質問。なければ空 */
  questions: string[];
  summary: string;
  /** 指示されたが、反映しなかったこと */
  held: string[];
  /** できたマイナーバージョン。直す所がなければ null */
  draft: PromptBrief | null;
}

/** 種類ごとの、最後のやり取り */
export type PromptTalks = Record<PromptKind, PromptTalk | null>;

export interface PromptCheck {
  problems: string[];
  hash: string;
  chars: number;
}

export type PickRole = "本命" | "挑戦";

/** 荒れるレースの選び方の、今の版（本命）と試す版（挑戦。ADR 0010）。name が null なら選べない */
export interface PickPromptInfo {
  /** DBの版の id。ファイルの版は null */
  id: number | null;
  name: string | null;
  hash: string | null;
  problem: string;
  /** 画面で選んだ版か、レース選び/挑戦/ の版。なければ null（本命だけで選ぶ） */
  challenger: { id: number | null; name: string; hash: string } | null;
  challenger_problem: string;
}

export interface PickItem {
  race_id: number;
  key: string;
  score: number;
  picked: boolean;
  reason: string;
  longshots: string[];
  /** 3連単の配当（100円あたり）。結果待ちなら null */
  trifecta: number | null;
}

/** 選んだ記録。選ばなかったレースも残す */
export interface PickRecord {
  id: number;
  date: string;
  provider: ProviderId;
  prompt_name: string;
  prompt_hash: string;
  /** 本命（今の版）か挑戦（試す版）か（ADR 0010） */
  role: PickRole;
  summary: string;
  created: string;
  items: PickItem[];
}

export interface PickBucket {
  races: number;
  settled: number;
  big: number;
  rate: number | null;
  median: number | null;
}

/** 同じ日に使った2つの版を、同じレースで比べた結果。a は先に使い始めた版 */
export interface PickPair {
  a: { name: string; hash: string };
  b: { name: string; hash: string };
  days: number;
  groups: Record<"both" | "a_only" | "b_only" | "neither" | "all", PickBucket>;
}

export interface PickCompare {
  target: number;
  pairs: PickPair[];
}

export interface PickStats {
  target: number;
  versions: { name: string; hash: string; days: number; picked: PickBucket; others: PickBucket }[];
}

/** 1日の予想を解説する動画（ADR 0011）。YouTube へは、利用者が押したときだけ上げる（ADR 0012） */
export interface ScriptLine {
  speaker: string;
  text: string;
}

/** 動画の種類。「答え合わせと反省」は、予想と結果にプロンプトの反省を加えたもの（ADR 0017） */
export type VideoKind = "予想" | "予想と結果" | "答え合わせと反省";

/** 動画に入れる反省の範囲。その日だけか、全期間か */
export type ReflectionScope = "day" | "all";

/** 動画に入れられる、プロンプトの反省1件。動画で話せない文は除いてある */
export interface VideoReflection {
  job: number;
  target: RevisionTarget;
  scope: string;
  created: string;
  /** 直した所の数 */
  edits: number;
  /** できた版。直す所がなければ null */
  version: number | null;
  status: string;
  summary: string;
  changes: string[];
  held: string[];
  /** 除いた文がある */
  left_out: boolean;
}

export type VideoReflections = Record<ReflectionScope, VideoReflection[]>;

export interface VideoRecord {
  id: number;
  /** 結果が入った動画か */
  results: boolean;
  kind: VideoKind;
  state: "台本を作っています" | "動画を作っています" | "台本の確認待ち" | "完成" | "失敗" | "未完成";
  detail: string;
  title: string;
  description: string;
  file: boolean;
  duration: number | null;
  /** セリフは話し手つき。昔の1人の台本は文字列だけ（ずんだもんのセリフ） */
  script: { title: string; scenes: Record<string, (string | ScriptLine)[]> } | null;
  provider: ProviderId;
  /** 台本を書いたモデルの名前。分からなければ空 */
  model: string;
  /** 台本への指示。なければ空 */
  instruction: string;
  /** 台本に使ったプロンプトの版。版を管理する前の動画は null */
  prompt: PromptBrief | null;
  /** できた動画に使ったレイアウトの名前。記録がなければ空 */
  layout: string;
  /** 画面で台本を直した */
  edited: boolean;
  /** 台本を直した後、動画をまだ作り直していない */
  pending: boolean;
  created: string;
}

/** 台本の中身。セリフは、場面の id ごと */
export interface VideoScript {
  title: string;
  scenes: Record<string, ScriptLine[]>;
}

/** 台本を直す画面の中身（ADR 0022） */
export interface VideoScriptView {
  id: number;
  /** 今の台本の印。保存するときに送る */
  version: string;
  /** 話す順の場面と、画面に出る見出し・表（変えられない） */
  scenes: { id: string; heading: string; table: string[] }[];
  script: VideoScript;
  /** AIが書いた台本。直していなければ null */
  original: VideoScript | null;
  pending: boolean;
  /** 動画を一度でも作った */
  made: boolean;
  /** 試し見で、セリフの後に空ける間（ミリ秒） */
  gap_ms: number;
  busy: boolean;
  limits: { lines: number; chars: number; title: number };
}

/** 言葉の読み方（ADR 0021） */
export interface VideoReading {
  id: number;
  word: string;
  /** カタカナ */
  reading: string;
  /** 声が下がる所。0は下がらない、nはn拍めの後、nullは VOICEVOX に任せる（ADR 0027） */
  accent: number | null;
}

/** 登録する前の読み方 */
export type ReadingDraft = Omit<VideoReading, "id">;

/** 台本に出てくる、まだ読み方を登録していない言葉 */
export interface ReadingCandidates {
  /** 調べた台本の数 */
  videos: number;
  words: { word: string; count: number; /** 出てくるセリフ */ example: string }[];
}

/** 動画の話し手。APIのURLに使う名前 */
export type SpeakerId = "zundamon" | "metan";

/** 素材の出どころ。取り込んだものを先に使い、なければ利用者がフォルダに置いたものを使う */
interface AssetState {
  source: "取り込み" | "フォルダ" | "なし";
  /** 中身が変わると変わる印 */
  version: string;
}

export interface VideoAssets {
  /** ずんだもん、四国めたんの順 */
  characters: (AssetState & { name: string; poses: number; all_poses: number; credit: string })[];
  bgm: (AssetState & { kind: "normal" | "win" | "lose" })[];
  /** 画面で書いた、曲の作者の表記（1行に1つ） */
  bgm_credit: string;
  /** 説明欄に載る、曲の作者の表記 */
  bgm_credits: string[];
  background: AssetState & { credit: string };
}

/** 1人の話し方。100（高さは 0）が VOICEVOX のふつうの声 */
export interface VoiceSettings {
  speed: number;
  pitch: number;
  intonation: number;
  volume: number;
}

export interface SoundSettings {
  zundamon: VoiceSettings;
  metan: VoiceSettings;
  /** セリフの後の間（ミリ秒） */
  gap_ms: number;
  /** 声に対する BGM の大きさ（%）。0 なら流さない */
  bgm_volume: number;
}

export interface VideoSound {
  settings: SoundSettings;
  standard: SoundSettings;
  /** 画面で決めた値がある（なければ標準） */
  saved: boolean;
}

export interface VideoLayoutSettings {
  left: "四国めたん" | "ずんだもん";
  characters: boolean;
  character_scale: number;
  table_width: number;
  table_size: number;
  subtitle_size: number;
  header_color: string;
  background_color: string;
  zundamon_color: string;
  metan_color: string;
  use_background: boolean;
  panel: number;
}

/** 動画のレイアウト。id が null なら、変えられない「標準」 */
export interface VideoLayout {
  id: number | null;
  name: string;
  settings: VideoLayoutSettings;
  /** これから作る動画に使う */
  active: boolean;
}

/** 詳細の画面に出す動画1本 */
export interface VideoDetail extends VideoRecord {
  plan_id: number;
  date: string;
  /** 同じ予想の動画を作っている。作り直しを頼めない */
  busy: boolean;
}

/** 動画を作る条件。このブラウザに残す */
export interface VideoForm {
  provider: ProviderId;
  /** 空なら、おすすめのモデル */
  model: string;
  instruction: string;
  /** 台本ができたら止める。確かめてから動画を作る */
  hold: boolean;
}

/** YouTube の公開範囲（ADR 0012）。既定は非公開 */
export type YoutubePrivacy = "private" | "unlisted" | "public";

export interface YoutubePlaylist {
  id: string;
  title: string;
  privacy: string;
}

export interface YoutubeSettings {
  channel_id: string;
  /** 基本タイトル。{title} {date} {kind} を置き換える */
  title_template: string;
  tags: string[];
  privacy: YoutubePrivacy;
  category: string;
  playlists: YoutubePlaylist[];
  playlist_prediction: string;
  playlist_results: string;
}

export interface YoutubeStatus {
  /** Google Cloud のクライアントの ID と secret が設定してある */
  configured: boolean;
  connected: boolean;
  channel: { id: string; title: string } | null;
  /** つないだチャンネルが、設定のチャンネルと同じ */
  matches: boolean;
  redirect_uri: string;
  settings: YoutubeSettings;
}

export interface YoutubeDraft {
  title: string;
  description: string;
  tags: string[];
  privacy: YoutubePrivacy;
  category: string;
  playlist_id: string;
  channel_id: string;
}

export interface YoutubeUploadRecord {
  id: number;
  /** 要確認：送った後で切れた。上がっているかもしれないので、YouTube Studio で確かめる。
   * 中止中：中止を頼み、worker が止めるのを待っている */
  status: "待ち" | "上げています" | "完了" | "失敗" | "要確認" | "中止中" | "中止";
  /** 今していること・待っている理由（順番待ち、送った割合など） */
  detail: string;
  /** しばらく進んでいない。止まっているかもしれない */
  frozen: boolean;
  can_cancel: boolean;
  note: string;
  title: string;
  privacy: string;
  youtube_id: string;
  created: string;
}

/** X にポストする文の材料。確定した買い目と、予想の記録から作る */
export interface VideoPostFacts {
  date: string;
  style: string;
  /** 結果が入った動画か */
  results: boolean;
  kind: VideoKind;
  races: {
    venue: string;
    number: number;
    name: string;
    /** 印 → [馬番, 馬名] */
    marks: Record<string, [number, string][]>;
    types: string[];
    points: number;
    amount: number;
    /** 結果がまだなら null */
    result: PostResult | null;
  }[];
  win5: { points: number; amount: number; result: PostResult | null } | null;
  amount: number;
  /** 予想と結果の動画だけ */
  total: { profit: number; roi: number | null; waiting: number } | null;
}

export interface PostResult {
  hit: boolean;
  payout: number;
}

/** アップの入力欄に要る情報（GET /videos/{id}/youtube） */
export interface YoutubeUploadInfo {
  video: {
    id: number;
    plan_id: number;
    date: string;
    results: boolean;
    kind: VideoKind;
    /** 動画のファイルがある */
    file: boolean;
    created: string;
  };
  draft: YoutubeDraft;
  /** 予想の記録が足りず、文を作れないときは null */
  post: VideoPostFacts | null;
  /** 選んだサムネイルの印。画像が変わると変わる。選んでいなければ空（ADR 0015） */
  thumbnail: string;
  uploads: YoutubeUploadRecord[];
}

/** VOICEVOX（ずんだもんの声）の状態。起動・停止は Mac 上の橋渡しが行う */
export interface VoicevoxStatus {
  running: boolean;
  version: string;
  /** 橋渡しが動いている（動いていないと、画面から起動・停止できない） */
  bridge: boolean;
  /** 頼んで、まだ終わっていないこと（"起動" | "停止" | ""） */
  busy: string;
  last: { action?: "start" | "stop"; ok?: boolean; message?: string; at?: number };
}

/** 検索の結果。options は、上の段の条件に合う選択肢 */
export interface SearchPage<T> {
  total: number;
  page: number;
  size: number;
  options: { years: number[]; months: number[]; dates: string[]; venues: string[]; numbers: number[] };
  items: T[];
}

/** レース結果の一覧の1行。null は「未取得」 */
export interface ResultSummary {
  key: string;
  date: string;
  venue: string;
  number: number;
  /** 出馬表を集めてあれば、その番号 */
  race_id: number | null;
  name: string | null;
  grade: string | null;
  class_name: string | null;
  surface: string | null;
  distance: number | null;
  starters: number | null;
  top3: number[];
  trifecta: number | null;
}

export interface ResultRunner {
  place: string | null;
  umaban: number | null;
  name: string | null;
  sex: string | null;
  age: number | null;
  weight: number | null;
  jockey: string | null;
  body_weight: number | null;
  pop: number | null;
  odds: number | null;
}

export interface ResultDetail extends ResultSummary {
  direction: string | null;
  weight_rule: string | null;
  weather: string | null;
  going: string | null;
  start_time: string | null;
  /** 全頭の着順があるか。なければ3着まで */
  complete: boolean;
  runners: ResultRunner[];
  cancelled: { umaban: number; name: string | null }[];
  payouts: { type: string; combo: string; yen: number }[];
}
