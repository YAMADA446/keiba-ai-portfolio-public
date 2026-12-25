import type { ReviewData } from "@/lib/types";

function Bar({ label, value }: { label: string; value: number }) {
  return (
    <div className="bar" title={`${label} ${value}%`}>
      <span>{label}</span>
      <i style={{ width: `${value}%` }} />
      <b>{value}%</b>
    </div>
  );
}

/** 印を付けた馬が、どのくらい上位に来たか */
export function AccuracySection({ data }: { data: ReviewData["accuracy"] }) {
  return (
    <section>
      <h2>採点の当たり具合（{data.races}レース、見送りを含む）</h2>
      {data.races === 0 ? (
        <p className="sub">予想と結果のそろったレースは、まだありません。</p>
      ) : (
        <>
          <Bar label="◎の1着" value={data.honmei_win} />
          <Bar label="◎の3着以内" value={data.honmei_place} />
          <Bar label="3着以内が無印" value={data.unmarked} />
          <Bar label="2着が無印" value={data.second_unmarked} />
          <p className="sub">「注」も印に数えています。</p>
        </>
      )}
    </section>
  );
}
