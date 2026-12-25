import { percent, yen } from "@/lib/format";
import type { MethodRow } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["方法", "レース", "◎1着", "◎3着内", "3着内が無印", "的中", "収支", "回収率"];

export function MethodTable({ title, rows }: { title: string; rows: MethodRow[] }) {
  if (rows.length === 0) return null;
  return (
    <section>
      <h2>{title}</h2>
      <DataTable headers={HEADERS}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>{row.name}</td>
            <td>{row.races}</td>
            <td>{row.honmei_win}%</td>
            <td>{row.honmei_place}%</td>
            <td>{row.unmarked}%</td>
            <td>
              {row.hits}/{row.bought}
            </td>
            <td>{yen(row.profit)}</td>
            <td>{percent(row.roi)}</td>
          </tr>
        ))}
      </DataTable>
    </section>
  );
}
