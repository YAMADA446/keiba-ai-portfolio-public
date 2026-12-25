import { percent, signedYen, yen } from "@/lib/format";
import type { Totals } from "@/lib/types";

import { Kpi } from "../Kpi";

export function MoneySection({ title, totals, note }: { title: string; totals: Totals; note?: string }) {
  return (
    <section>
      <h2>{title}</h2>
      <Kpi
        items={[
          ["投資", yen(totals.stake)],
          ["返還", yen(totals.refund)],
          ["払戻", yen(totals.payout)],
          ["収支", signedYen(totals.profit)],
          ["回収率", percent(totals.roi)],
          ["的中", `${totals.hits}/${totals.races}`],
        ]}
      />
      {note && <p className="sub">{note}</p>}
    </section>
  );
}
