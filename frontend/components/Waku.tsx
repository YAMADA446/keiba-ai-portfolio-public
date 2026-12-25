/** 馬番を、枠の色の丸いバッジで出す。枠が分からないときは数字だけ */
export function Waku({ umaban, waku }: { umaban: number; waku: number | null | undefined }) {
  if (!waku || waku < 1 || waku > 8) return <>{umaban}</>;
  return (
    <span className={`waku w${waku}`} title={`${waku}枠`}>
      {umaban}
    </span>
  );
}
