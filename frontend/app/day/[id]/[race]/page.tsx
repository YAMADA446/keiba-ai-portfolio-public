"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";

import { TicketEntry } from "@/components/day/TicketEntry";
import { TicketLinks } from "@/components/day/TicketLinks";
import { ErrorMessage } from "@/components/ErrorMessage";
import { api, messageOf } from "@/lib/api";
import { japaneseDate } from "@/lib/format";
import { useFetched, usePolling } from "@/lib/hooks";
import type { DayPlan, RaceDetail } from "@/lib/types";

/** 1レースの買い目を大きく見せ、ネット投票への手入力を助ける。見るだけで、記録は変えない */
export default function TicketPage() {
  const { id, race } = useParams<{ id: string; race: string }>();
  const raceId = Number(race);
  const [plan, setPlan] = useState<DayPlan | null>(null);
  const [loadError, setLoadError] = useState("");
  const load = useCallback(async () => {
    try {
      setPlan(await api<DayPlan>(`/plans/${id}`));
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [id]);
  usePolling(load, 5000); // 確定前は、オッズの取り直しで買い目が変わる
  const { data, error } = useFetched<RaceDetail>(`/races/${race}`);
  const detail = data?.id === raceId ? data : null; // 前のレースの馬名を出さない

  if (!plan) return loadError ? <ErrorMessage message={loadError} /> : <p>読み込み中…</p>;
  const item = plan.bets.items.find((x) => x.id === raceId);
  return (
    <>
      <TicketLinks plan={plan} raceId={raceId} />
      <h1>{item ? `${item.venue}${item.number}R ${item.name}` : "買い目"}</h1>
      <ErrorMessage message={loadError || error} />
      {item && (
        <p>
          {japaneseDate(plan.date)}／<b>{item.start_time}発走</b>／
          <Link href={`/races/${item.id}`}>採点と出馬表を見る</Link>
        </p>
      )}
      {!plan.locked && (
        <p className="err">まだ確定していない買い目です。オッズを取り直すと変わることがあります。</p>
      )}
      {!item && <p>この予想に、このレースはありません。</p>}
      {item?.skip && <p>このレースは買いません（{item.skip_reason}）。</p>}
      {item && !item.skip && (
        <TicketEntry
          key={item.id}
          planId={plan.id}
          item={item}
          unit={plan.bets.unit}
          runners={detail?.race.runners ?? []}
          cancelled={detail?.predictions[plan.config.provider]?.cancelled ?? []}
        />
      )}
    </>
  );
}
