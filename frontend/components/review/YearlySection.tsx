import { japaneseDate, percent, signedYen, yen } from "@/lib/format";
import type { Yearly } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["年", "数えた日", "投資", "返還", "払戻", "収支", "回収率", "結果待ち"];

/** 年ごとの収支。上で選んだ日付に関係なく、すべての年を出す */
export function YearlySection({ data }: { data: Yearly }) {
  return (
    <section>
      <h2>年の収支</h2>
      {data.years.length === 0 ? (
        <p className="sub">{data.start}年の開催日から数えます。まだ結果がありません。</p>
      ) : (
        <DataTable headers={HEADERS}>
          {data.years.map((x) => (
            <tr key={x.year}>
              <td>{x.year}年</td>
              <td>
                {japaneseDate(x.until)}まで（{x.days}開催日）
              </td>
              <td>{yen(x.stake)}</td>
              <td>{yen(x.refund)}</td>
              <td>{yen(x.payout)}</td>
              <td>{signedYen(x.profit)}</td>
              <td>{percent(x.roi)}</td>
              <td>{x.waiting > 0 ? `${x.waiting}件` : "なし"}</td>
            </tr>
          ))}
        </DataTable>
      )}
      <p className="sub">
        確定した買い目（WIN5を含む）を、毎年1月1日に0円から数え直します。同じ日に2つ以上確定したときは、最後に確定した1つだけを数えるので、「確定した買い目の結果」の合計とは違うことがあります。動画の「◯年の収支」と同じ数え方です。
      </p>
    </section>
  );
}
