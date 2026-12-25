/** 検索の条件。URLに残す名前と、APIへ渡す名前は同じ */
export const RESULT_CONDITIONS = ["year", "month", "date", "venue", "number", "payout"] as const;
export type Condition = (typeof RESULT_CONDITIONS)[number];
/** 出馬表では、レースと配当では探さない */
export const CARD_CONDITIONS: readonly Condition[] = ["year", "month", "date", "venue"];

const VALID: Record<Condition, RegExp> = {
  year: /^[12]\d{3}$/,
  month: /^([1-9]|1[0-2])$/,
  date: /^\d{4}-\d{2}-\d{2}$/,
  venue: /^.{1,20}$/,
  number: /^([1-9]|1[0-2])$/,
  payout: /^[1-9]\d{0,8}$/,
};

/** URLの条件を読む。ないとき、読めないとき、その画面で使わない条件（keys にない）は空（すべて） */
export function conditionsOf(query: URLSearchParams, keys: readonly Condition[]): Record<Condition, string> {
  const read = (key: Condition) => {
    if (!keys.includes(key)) return "";
    const value = query.get(key) ?? "";
    return VALID[key].test(value) ? value : "";
  };
  return {
    year: read("year"),
    month: read("month"),
    date: read("date"),
    venue: read("venue"),
    number: read("number"),
    payout: read("payout"),
  };
}

/** APIへ渡す条件。空の条件は付けない */
export function searchQuery(query: URLSearchParams, keys: readonly Condition[]): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(conditionsOf(query, keys))) if (value) params.set(key, value);
  const page = query.get("page") ?? "";
  if (/^[1-9]\d{0,5}$/.test(page)) params.set("page", page);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** 条件を1つ変えたときの、URLの変え方。ページと、開いているレースは閉じる。
 * 年か月を変えたら、前の月の開催日は外す */
export function conditionChange(key: Condition, value: string): Record<string, string | null> {
  const month = key === "year" || key === "month";
  return { [key]: value || null, ...(month ? { date: null } : {}), page: null, open: null };
}

/** 選んだ値が、選べる一覧にないときは足す（例：その月に開催のない競馬場を選んだまま月を変えた） */
export const withChosen = (options: string[], chosen: string) =>
  chosen && !options.includes(chosen) ? [...options, chosen] : options;

/** 1レースに決まる条件か。年と月は開催日で分かるので、なくてよい */
export const pointsToOneRace = ({ date, venue, number }: Record<Condition, string>) =>
  Boolean(date && venue && number);
