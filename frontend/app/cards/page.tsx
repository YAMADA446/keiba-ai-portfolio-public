"use client";

import { Suspense } from "react";

import { CardDetail } from "@/components/search/CardDetail";
import { RaceSearch } from "@/components/search/RaceSearch";
import { japaneseDate } from "@/lib/format";
import { CARD_CONDITIONS } from "@/lib/search";
import type { RaceSummary } from "@/lib/types";

const HEADERS = ["開催日", "会場", "レース", "条件", "頭数", "発走", "結果"];

export default function CardsPage() {
  return (
    <>
      <h1>出馬表</h1>
      <Suspense>
        <RaceSearch<RaceSummary>
          path="/races/search"
          fields={CARD_CONDITIONS}
          headers={HEADERS}
          idOf={(race) => String(race.id)}
          row={(race, open) => (
            <tr key={race.id}>
              <td>{japaneseDate(race.date)}</td>
              <td>{race.venue}</td>
              <td>
                <button className="s small" onClick={open}>
                  {race.number}R {race.name}
                </button>
              </td>
              <td>{race.course}</td>
              <td>{race.runners}頭</td>
              <td>{race.start_time}</td>
              <td>{race.has_result ? "あり" : "まだ"}</td>
            </tr>
          )}
          detail={(id) => <CardDetail key={id} id={id} />}
        />
      </Suspense>
    </>
  );
}
