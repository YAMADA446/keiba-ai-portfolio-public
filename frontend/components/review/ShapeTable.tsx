import { japaneseDate, percent, signedYen, yen } from "@/lib/format";
import type { ShapeCompare, ShapeRow } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["形", "レース", "1レースの点数", "的中", "投資", "収支", "回収率", "最大の1本を除く"];

function Period({ title, rows }: { title: string; rows: ShapeRow[] }) {
  return (
    <>
      <h3>{title}</h3>
      {rows[0].races === 0 ? (
        <p className="sub">まだ結果がありません。</p>
      ) : (
        <DataTable headers={HEADERS}>
          {rows.map((row) => (
            <tr key={row.name}>
              <td>{row.name}</td>
              <td>{row.races}</td>
              <td>{row.points}</td>
              <td>
                {row.hits}/{row.races}
              </td>
              <td>{yen(row.stake)}</td>
              <td>{signedYen(row.profit)}</td>
              <td>{percent(row.roi)}</td>
              <td>{percent(row.roi_without_best)}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </>
  );
}

/** 3連単の買い目の形を、同じレースで比べる。案は記録だけで、買い目には使わない */
export function ShapeTable({ data }: { data: ShapeCompare }) {
  if (data.after[0].races + data.before[0].races === 0) return null;
  return (
    <section>
      <h2>買い目の形を、同じレースで比べる（3連単）</h2>
      <Period title={`案を決めた後のレース（${japaneseDate(data.since)} から）`} rows={data.after} />
      <Period title="案を作るのに使ったレース（参考）" rows={data.before} />
      <p className="sub">
        「{data.after[1].name}
        」は記録だけで、提案する買い目は変わりません。見送ったレースは、どちらの形でも数えません。判断には「案を決めた後のレース」を使います。参考の表は、その結果を見て案を選んだので、良く見えるのが当たり前です。的中は少なく、配当の差も大きいので、「最大の1本を除く」回収率も一緒に見てください。
      </p>
    </section>
  );
}
