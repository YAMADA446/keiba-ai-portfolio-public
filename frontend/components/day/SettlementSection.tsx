import { percent, signedYen, yen } from "@/lib/format";
import type { Settlement } from "@/lib/types";

import { DataTable } from "../DataTable";
import { Kpi } from "../Kpi";

export function SettlementSection({ settlement }: { settlement: Settlement }) {
  const { total, win5 } = settlement;
  const types = Object.entries(settlement.by_type); // WIN5だけを買った日は空
  return (
    <section>
      <h2>この買い目の結果</h2>
      <Kpi
        items={[
          ["投資", yen(total.stake)],
          ["返還", yen(total.refund)],
          ["払戻", yen(total.payout)],
          ["収支", signedYen(total.profit)],
          ["回収率", percent(total.roi)],
        ]}
      />
      {settlement.waiting > 0 && <p className="sub">結果待ち：{settlement.waiting}件</p>}
      {win5 && (
        <p>
          WIN5：{win5.hit ? `的中 ${yen(win5.payout)}` : "不的中"}（勝ち馬{" "}
          {win5.winners.map((horses) => horses.join("/")).join("-")}）
        </p>
      )}
      {types.length > 0 && (
        <DataTable headers={["券種", "投資", "返還", "払戻", "当たり"]}>
          {types.map(([type, row]) => (
            <tr key={type}>
              <td>{type}</td>
              <td>{yen(row.stake)}</td>
              <td>{yen(row.refund)}</td>
              <td>{yen(row.payout)}</td>
              <td>{row.hits}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </section>
  );
}
