/** 今のURLの ? の後ろを、一部だけ変える。値が null の項目は消す */
export function withQuery(search: string, changes: Record<string, string | null>): string {
  const query = new URLSearchParams(search);
  for (const [key, value] of Object.entries(changes)) {
    if (value === null) query.delete(key);
    else query.set(key, value);
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

/** URLの plan（予想の番号）。番号でなければ null */
export const planIdOf = (text: string | null) => (text && /^[1-9]\d{0,8}$/.test(text) ? Number(text) : null);

/** 答え合わせで、全期間を表すURLの値 */
export const ALL_DAYS = "all";

/** URLの date から、答え合わせの日付を決める。空は全期間。読めないときは latest（直前の開催日） */
export function reviewDate<T>(text: string | null, latest: T): string | T {
  if (text === ALL_DAYS) return "";
  return text && /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : latest;
}

/** 答え合わせのタブ。URLの tab に残す */
export const REVIEW_TABS = ["money", "score", "bets", "revise"] as const;
export type ReviewTab = (typeof REVIEW_TABS)[number];

/** URLの tab から、開くタブを決める。ないときや読めないときは、最初の「成績」 */
export const reviewTab = (text: string | null): ReviewTab =>
  REVIEW_TABS.find((tab) => tab === text) ?? "money";

/** 動画の設定のタブ。URLの tab に残す */
export const VIDEO_TABS = ["readings", "sound", "assets", "layouts"] as const;
export type VideoTab = (typeof VIDEO_TABS)[number];

/** URLの tab から、開くタブを決める。ないときや読めないときは、最初の「読み方」 */
export const videoTab = (text: string | null): VideoTab =>
  VIDEO_TABS.find((tab) => tab === text) ?? "readings";

/** 開いている画面が、メニューのどの項目か。レースの詳細は「レース一覧」に入る */
export function isCurrent(path: string, href: string): boolean {
  if (href === "/") return path === "/" || path.startsWith("/races/");
  return path === href || path.startsWith(`${href}/`);
}
