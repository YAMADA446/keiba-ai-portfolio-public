import { percent, yen } from "@/lib/format";
import type { PickBucket, PickStats } from "@/lib/types";

import { DataTable } from "../DataTable";

const HEADERS = ["選び方の版", "日数", "", "レース", "結果あり", "狙う配当以上", "割合", "配当の中央値"];

function Cells({ label, bucket }: { label: string; bucket: PickBucket }) {
  return (
    <>
      <td>{label}</td>
      <td>{bucket.races}</td>
      <td>{bucket.settled}</td>
      <td>{bucket.big}</td>
      <td>{percent(bucket.rate)}</td>
      <td>{bucket.median == null ? "—" : yen(bucket.median)}</td>
    </>
  );
}

/** 選び方の版ごとに、選んだレースと選ばなかったレースの結果を比べる（ADR 0008） */
export function PickStatsTable({ stats }: { stats: PickStats }) {
  if (stats.versions.length === 0) return null;
  return (
    <section>
      <h2>荒れるレースの選び方を比べる</h2>
      <DataTable headers={HEADERS}>
        {stats.versions.flatMap((v) => [
          <tr key={`${v.hash}-picked`}>
            <td rowSpan={2}>
              {v.name}
              <br />
              <small>{v.hash}</small>
            </td>
            <td rowSpan={2}>{v.days}</td>
            <Cells label="選んだ" bucket={v.picked} />
          </tr>,
          <tr key={`${v.hash}-others`}>
            <Cells label="選ばなかった" bucket={v.others} />
          </tr>,
        ])}
      </DataTable>
      <p className="sub">
        狙う配当：3連単 {yen(stats.target)}
        以上（100円あたり）。同じ日を同じ版で選び直したときは、最後の結果だけを数えます。日数が少ないうちは、偶然の差が大きいです。
      </p>
    </section>
  );
}
