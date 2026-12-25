import Link from "next/link";

import type { RaceDetail } from "@/lib/types";

/** 一覧へ戻るリンクと、同じ競馬場の前後のレースへのリンク */
export function RaceLinks({ detail }: { detail: RaceDetail }) {
  const { race, neighbors } = detail;
  const list = new URLSearchParams({ date: race.date, venue: race.venue });
  return (
    <nav className="links" aria-label="レースの移動">
      <Link href={`/?${list}`}>← {race.venue}のレース一覧へ戻る</Link>
      {neighbors.previous && (
        <Link href={`/races/${neighbors.previous.id}`}>前のレース（{neighbors.previous.number}R）</Link>
      )}
      {neighbors.next && (
        <Link href={`/races/${neighbors.next.id}`}>次のレース（{neighbors.next.number}R）</Link>
      )}
    </nav>
  );
}
