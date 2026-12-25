import { japaneseDate, percent, PROVIDER_NAMES, signedYen, yen } from "@/lib/format";
import type { LockedResults } from "@/lib/types";

import { DataTable } from "../DataTable";
import { Kpi } from "../Kpi";

const HEADERS = ["開催日", "AI", "券種", "投資", "返還", "払戻", "収支", "回収率", "結果待ち"];

/** 「1日の予想」で確定した買い目の成績。予算で見送ったレースは入らない */
export function LockedSection({ data }: { data: LockedResults }) {
  const { total, plans } = data;
  return (
    <section>
      <h2>確定した買い目の結果</h2>
      {plans.length === 0 ? (
        <p className="sub">確定した買い目はありません。</p>
      ) : (
        <>
          <Kpi
            items={[
              ["投資", yen(total.stake)],
              ["返還", yen(total.refund)],
              ["払戻", yen(total.payout)],
              ["収支", signedYen(total.profit)],
              ["回収率", percent(total.roi)],
            ]}
          />
          <DataTable headers={HEADERS}>
            {plans.map((plan) => (
              <tr key={plan.id}>
                <td>{japaneseDate(plan.date)}</td>
                <td>{PROVIDER_NAMES[plan.provider]}</td>
                <td>{plan.types.join("・")}</td>
                <td>{yen(plan.total.stake)}</td>
                <td>{yen(plan.total.refund)}</td>
                <td>{yen(plan.total.payout)}</td>
                <td>{signedYen(plan.total.profit)}</td>
                <td>{percent(plan.total.roi)}</td>
                <td>{plan.waiting > 0 ? `${plan.waiting}件` : "なし"}</td>
              </tr>
            ))}
          </DataTable>
          <p className="sub">
            「1日の予想」で確定した買い目だけを数えます（WIN5を含む）。同じ日に2つ確定すると、両方を足します。
          </p>
        </>
      )}
    </section>
  );
}
