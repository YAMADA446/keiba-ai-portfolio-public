import type { ModelUsage, ProviderId } from "./types";

export const PROVIDER_NAMES: Record<ProviderId, string> = {
  claude: "Claude",
  chatgpt: "ChatGPT",
  gemini: "Gemini",
};

export const yen = (amount: number) => `${amount.toLocaleString("ja-JP")}円`;
export const signedYen = (amount: number) => `${amount > 0 ? "+" : ""}${yen(amount)}`;
export const percent = (value: number | null) => (value == null ? "—" : `${value}%`);

/** トークン数を、読みやすい大きさでまとめる */
export function tokens(count: number) {
  if (count >= 10000) return `約${(count / 10000).toFixed(1)}万`;
  if (count >= 1000) return `約${(count / 1000).toFixed(1)}千`;
  return `約${count}`;
}

/** モデルごとのトークンの実績。推測では出さない */
export function tokenUsage(usage: ModelUsage) {
  if (usage.count === 0) return "トークン：未計測（このモデルの採点がまだありません）";
  return `トークン：1レースの採点で${tokens(usage.total)}（入力 ${tokens(usage.input)}・出力 ${tokens(usage.output)}、${usage.count}件の平均）`;
}

export const numbersIn = (text: string) => (text.match(/\d+/g) ?? []).map(Number);

const ORDERED_BETS = ["馬単", "3連単"];

/** 着順を当てる券種は矢印、組み合わせを当てる券種はハイフンでつなぐ */
export const combination = (type: string, numbers: number[]) =>
  numbers.join(ORDERED_BETS.includes(type) ? "→" : "-");

/** 買った組のオッズ。取得していない組と、読めなかった組は「未取得」 */
export function oddsText(odds: Record<string, number | null>, numbers: number[]) {
  const value = odds[numbers.join("-")];
  return value == null ? "未取得" : `${value.toLocaleString("ja-JP", { minimumFractionDigits: 1 })}倍`;
}

/** どれか1つが当たったときの払戻の幅。unit は1点の金額。オッズが1つもなければ null */
export function payoutRange(odds: Record<string, number | null>, unit: number) {
  const values = Object.values(odds).filter((value) => value !== null);
  if (values.length === 0) return null;
  const [low, high] = [Math.min(...values), Math.max(...values)].map((value) =>
    yen(Math.round(value * unit)),
  );
  return low === high ? low : `${low}〜${high}`;
}

/** 「馬番 人気」の行、または人気順の馬番の並び（3,1,5…）を読む */
export function parsePopularity(text: string): Record<number, number> {
  const rows = text
    .trim()
    .split(/\n+/)
    .map(numbersIn)
    .filter((row) => row.length > 0);
  if (rows.length === 1) {
    return Object.fromEntries(rows[0].map((number, index) => [number, index + 1]));
  }
  return Object.fromEntries(rows.filter((row) => row.length >= 2).map(([number, rank]) => [number, rank]));
}

/** 「10万円以上の見込み」の表示。オッズの発表前と、前に確定した買い目は「—」 */
export const chanceText = (chance?: number | null) =>
  chance === undefined || chance === null ? "—" : `${Math.round(chance * 100)}%`;

/** 金額を読む。全角の数字・カンマ・「円」も受け付ける。空や、金額でない文字なら null */
export function parseYen(text: string): number | null {
  const digits = text.normalize("NFKC").replace(/[,\s円]/g, "");
  return /^\d+$/.test(digits) ? Number(digits) : null;
}

/** 全部で何ページあるか。0件でも1ページとして数える */
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / size));
}

/** 文の中の「2026-12-13」を「2026年12月13日」にする。画面に出す日付は、この書き方にそろえる */
export const japaneseDate = (text: string) =>
  text.replace(
    /(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)/g,
    (_, year, month, day) => `${year}年${Number(month)}月${Number(day)}日`,
  );

/** 取れていない値は、推測で埋めずに「未取得」と出す */
export const orMissing = (value: string | number | null | undefined, unit = "") =>
  value === null || value === undefined || value === "" ? "未取得" : `${value}${unit}`;

/** 動画の長さを「1分48秒」の形にする。まだなければ空 */
export const minutes = (seconds: number | null) => {
  if (seconds === null) return "";
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}分${String(total % 60).padStart(2, "0")}秒`;
};

/** 日時を「2026/12/09 20:15」の形にする。日本時間で出す */
export function dateTime(iso: string): string {
  const parts = new Intl.DateTimeFormat("ja-JP", {
    timeZone: "Asia/Tokyo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${get("year")}/${get("month")}/${get("day")} ${get("hour")}:${get("minute")}`;
}

/** 「中京 芝：重（雨）」。発表を読んでいなければ「良（仮）」と書く */
export const goingText = (track: {
  venue: string;
  surface: string;
  going: string;
  assumed: boolean;
  weather: string;
}) =>
  `${track.venue} ${track.surface}：${track.going}` +
  (track.assumed ? "（仮）" : track.weather ? `（${track.weather}）` : "");
