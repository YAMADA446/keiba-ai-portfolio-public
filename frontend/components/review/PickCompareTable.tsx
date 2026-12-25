import { percent, yen } from "@/lib/format";
import type { PickCompare } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["分け方", "レース", "結果あり", "狙う配当以上", "割合", "配当の中央値"];

/** 同じ日に使った2つの版を、同じレースで比べる（ADR 0010）。「片方だけが選んだ」行が、版の差をいちばんよく表す */
export function PickCompareTable({ data }: { data: PickCompare }) {
  if (data.pairs.length === 0) return null;
  return (
    <section>
      <h2>2つの選び方を、同じレースで比べる</h2>
      {data.pairs.map((pair) => {
        const rows: [string, keyof typeof pair.groups][] = [
          ["両方が選んだ", "both"],
          [`${pair.a.name} だけが選んだ`, "a_only"],
          [`${pair.b.name} だけが選んだ`, "b_only"],
          ["どちらも選ばなかった", "neither"],
          ["全部のレース（物差し）", "all"],
        ];
        return (
          <div key={`${pair.a.hash}-${pair.b.hash}`}>
            <p>
              {pair.a.name} と {pair.b.name}（両方で選んだ日：{pair.days}日）
            </p>
            <DataTable headers={HEADERS}>
              {rows.map(([label, key]) => {
                const b = pair.groups[key];
                return (
                  <tr key={key}>
                    <td>{label}</td>
                    <td>{b.races}</td>
                    <td>{b.settled}</td>
                    <td>{b.big}</td>
                    <td>{percent(b.rate)}</td>
                    <td>{b.median == null ? "—" : yen(b.median)}</td>
                  </tr>
                );
              })}
            </DataTable>
          </div>
        );
      })}
      <p className="sub">
        狙う配当：3連単 {yen(data.target)}
        以上（100円あたり）。2つの版が同じ日に選んだレースだけを比べます。「だけが選んだ」レースの割合が「全部のレース」より高い版ほど、選び方が効いています。選んだレースが100件ほどたまるまでは、偶然の差が大きいです。
      </p>
    </section>
  );
}
