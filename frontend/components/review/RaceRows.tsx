import Link from "next/link";

import { japaneseDate, yen } from "@/lib/format";
import type { ReviewRow } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["レース", "着順", "評価順位", "3連単", "提案の収支", "実際の収支", "反省"];

export function RaceRows({ rows }: { rows: ReviewRow[] }) {
  const days = new Set(rows.map((row) => row.date)); // 1日分なら、日付は上の欄で分かる
  return (
    <section>
      <h2>レース別</h2>
      <DataTable headers={HEADERS}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>
              <Link href={`/races/${row.id}`}>
                {days.size > 1 && `${japaneseDate(row.date)} `}
                {row.venue}
                {row.number}R {row.name}
              </Link>
            </td>
            <td>{row.order.join("-")}</td>
            <td>{row.ranks ? row.ranks.map((rank) => rank ?? "—").join("-") : "予想なし"}</td>
            <td>{yen(row.payout100)}</td>
            <td>{row.proposed ? yen(row.proposed.profit) : "見送り"}</td>
            <td>{yen(row.actual.payout + row.actual.refund - row.actual.stake)}</td>
            <td className="w">{row.note}</td>
          </tr>
        ))}
      </DataTable>
      {rows.length === 0 && <p className="sub">結果はまだありません。</p>}
    </section>
  );
}
