import type { RaceSummary } from "./types";

export interface VenueRaces {
  venue: string;
  races: RaceSummary[];
}

export interface DayRaces {
  date: string;
  venues: VenueRaces[];
}

/** 日付（新しい順）と競馬場ごとに分ける。競馬場は届いた順、レースは番号順 */
export function groupRaces(races: RaceSummary[]): DayRaces[] {
  const days = new Map<string, Map<string, RaceSummary[]>>();
  for (const race of races) {
    const venues = days.get(race.date) ?? new Map<string, RaceSummary[]>();
    venues.set(race.venue, [...(venues.get(race.venue) ?? []), race]);
    days.set(race.date, venues);
  }
  return [...days.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([date, venues]) => ({
      date,
      venues: [...venues.entries()].map(([venue, list]) => ({
        venue,
        races: byRaceOrder(list),
      })),
    }));
}

/** 競馬場は届いた順のまま、その中を番号順に並べる（文字の順だと10Rが1Rの前に来る） */
export function byRaceOrder<T extends { venue: string; number: number }>(items: T[]): T[] {
  const venues = [...new Set(items.map((x) => x.venue))];
  return [...items].sort((a, b) => venues.indexOf(a.venue) - venues.indexOf(b.venue) || a.number - b.number);
}

/** 見送るレースを、理由ごとにまとめる。多い順。同じ数なら、先に出た理由が先 */
export function groupBySkipReason<T extends { skip_reason: string }>(
  items: T[],
): { reason: string; items: T[] }[] {
  const groups = new Map<string, T[]>();
  for (const item of items) groups.set(item.skip_reason, [...(groups.get(item.skip_reason) ?? []), item]);
  return [...groups.entries()]
    .map(([reason, list]) => ({ reason, items: list }))
    .sort((a, b) => b.items.length - a.items.length);
}

/** 予算を超えて見送ったときの理由（backend の highpay.OVER_BUDGET と同じ） */
export const OVER_BUDGET = "予算を超えるため見送り";

/** 予算を超えて見送ったレースも全部買うには、予算をあといくら増やせばよいか */
export const extraBudget = (items: { amount: number }[], left: number) =>
  Math.max(0, items.reduce((sum, item) => sum + item.amount, 0) - left);

/** 買うレースと見送るレースに分ける。並びは変えない */
export function splitBySkip<T extends { skip: boolean }>(items: T[]): { buy: T[]; skip: T[] } {
  return { buy: items.filter((x) => !x.skip), skip: items.filter((x) => x.skip) };
}
