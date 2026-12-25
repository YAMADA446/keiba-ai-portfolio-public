"use client";

import { Suspense } from "react";

import { RaceSearch } from "@/components/search/RaceSearch";
import { ResultDetailView } from "@/components/search/ResultDetailView";
import { japaneseDate, orMissing, yen } from "@/lib/format";
import { RESULT_CONDITIONS } from "@/lib/search";
import type { ResultSummary } from "@/lib/types";

const HEADERS = ["開催日", "会場", "レース", "条件", "頭数", "1〜3着（馬番）", "3連単"];

export default function ResultsPage() {
  return (
    <>
      <h1>レース結果</h1>
      <Suspense>
        <RaceSearch<ResultSummary>
          path="/past/results"
          fields={RESULT_CONDITIONS}
          headers={HEADERS}
          idOf={(race) => race.key}
          row={(race, open) => (
            <tr key={race.key}>
              <td>{japaneseDate(race.date)}</td>
              <td>{race.venue}</td>
              <td>
                <button className="s small" onClick={open}>
                  {race.number}R {orMissing(race.name)}
                </button>
              </td>
              <td>{race.surface ? `${race.surface}${orMissing(race.distance, "m")}` : "未取得"}</td>
              <td>{orMissing(race.starters, "頭")}</td>
              <td>{race.top3.length > 0 ? race.top3.join("→") : "未取得"}</td>
              <td>{race.trifecta === null ? "未取得" : yen(race.trifecta)}</td>
            </tr>
          )}
          detail={(id) => <ResultDetailView key={id} id={id} />}
        />
      </Suspense>
    </>
  );
}
