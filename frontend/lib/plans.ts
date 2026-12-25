import { japaneseDate, PROVIDER_NAMES } from "./format";
import type { DayPlanSummary } from "./types";

const DAY = 24 * 60 * 60 * 1000;

/** 日付を「2026-12-13」の形にする。日本時間で出す */
const japanDate = (time: number) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo" }).format(new Date(time));

/** 予想を、最近（前日・当日と、これからの日）と過去に分ける。過去は、開催日の新しい順に並べる */
export function splitPlans(plans: DayPlanSummary[], now: Date) {
  const yesterday = japanDate(now.getTime() - DAY);
  return {
    recent: plans.filter((plan) => plan.date >= yesterday),
    past: plans
      .filter((plan) => plan.date < yesterday)
      .sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id),
  };
}

export const planLabel = (plan: DayPlanSummary) =>
  `${japaneseDate(plan.date)} ${plan.config.style} ${PROVIDER_NAMES[plan.config.provider]}${plan.locked ? "（確定）" : ""}`;
