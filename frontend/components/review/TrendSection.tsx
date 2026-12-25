"use client";

import { useState } from "react";

import { japaneseDate, signedYen, yen } from "@/lib/format";
import type { Trend } from "@/lib/types";

import { Choice } from "../Choice";
import { DataTable } from "../DataTable";
import { TrendChart } from "./TrendChart";

const HEADERS = ["開催日", "投資", "返還", "払戻", "この日の収支", "累計", "結果待ち"];

const KINDS: { key: keyof Trend; text: string; note: string }[] = [
  {
    key: "locked",
    text: "確定した買い目",
    note: "「1日の予想」で確定した買い目の成績です（WIN5を含む）。",
  },
  { key: "actual", text: "実際に買った分", note: "レースの画面で入れた、実際の購入と払戻です。" },
  {
    key: "proposed",
    text: "提案どおり（参考）",
    note: "レースの画面に出る基本形を、全レースで買ったことにして計算します。「1日の予想」の買い目とは別で、実際の成績ではありません。",
  },
];

/** 開催日ごとの収支の累計。上で選んだ日付に関係なく、全期間を出す */
export function TrendSection({ trend }: { trend: Trend }) {
  const [selected, setSelected] = useState<keyof Trend>("locked");
  const kind = KINDS.find((x) => x.key === selected) ?? KINDS[0];
  const days = trend[kind.key];
  return (
    <section>
      <h2>収支の推移（全期間の累計）</h2>
      <Choice
        label="見るもの"
        items={KINDS}
        selected={selected}
        onSelect={(key) => setSelected(key as keyof Trend)}
      />
      {days.length === 0 ? (
        <p className="sub">まだ結果がありません。</p>
      ) : (
        <>
          <TrendChart key={kind.key} days={days} name={kind.text} />
          <p className="sub">
            {kind.note}
            {days.length === 1 && "まだ1日分なので、線はありません。"}
          </p>
          <details>
            <summary>日ごとの数字を見る（{days.length}日分）</summary>
            <DataTable headers={HEADERS}>
              {[...days].reverse().map((day) => (
                <tr key={day.date}>
                  <td>{japaneseDate(day.date)}</td>
                  <td>{yen(day.stake)}</td>
                  <td>{yen(day.refund)}</td>
                  <td>{yen(day.payout)}</td>
                  <td>{signedYen(day.profit)}</td>
                  <td>{signedYen(day.cumulative)}</td>
                  <td>{day.waiting > 0 ? `${day.waiting}件` : "なし"}</td>
                </tr>
              ))}
            </DataTable>
          </details>
        </>
      )}
    </section>
  );
}
