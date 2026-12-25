import Link from "next/link";

import { byRaceOrder, splitBySkip } from "@/lib/races";
import type { DayPlan } from "@/lib/types";

/** 1日の予想へ戻るリンクと、買うレースの前後へのリンク。並びは1日の予想の表と同じ */
export function TicketLinks({ plan, raceId }: { plan: DayPlan; raceId: number }) {
  const { buy } = splitBySkip(byRaceOrder(plan.bets.items));
  const at = buy.findIndex((item) => item.id === raceId);
  const previous = at > 0 ? buy[at - 1] : undefined;
  const next = at >= 0 ? buy[at + 1] : undefined;
  return (
    <nav className="links" aria-label="買うレースの移動">
      <Link href={`/day?plan=${plan.id}`}>← 1日の予想へ戻る</Link>
      {previous && (
        <Link href={`/day/${plan.id}/${previous.id}`}>
          前の買うレース（{previous.venue}
          {previous.number}R）
        </Link>
      )}
      {next && (
        <Link href={`/day/${plan.id}/${next.id}`}>
          次の買うレース（{next.venue}
          {next.number}R）
        </Link>
      )}
    </nav>
  );
}
