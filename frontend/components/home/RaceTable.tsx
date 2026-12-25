"use client";

import Link from "next/link";

import { japaneseDate } from "@/lib/format";
import { useQuery } from "@/lib/hooks";
import { groupRaces } from "@/lib/races";
import type { RaceSummary } from "@/lib/types";

import { Choice } from "../Choice";
import { DataTable } from "../DataTable";

function stateOf(race: RaceSummary) {
  if (race.has_result) return "答え合わせ済み";
  return race.predicted ? `予想済み（自信度 ${race.confidence}）` : "収集済み";
}

export function RaceTable({ races }: { races: RaceSummary[] }) {
  // 選んだ日付と競馬場はURLに残す。レースの詳細から戻ったときも、同じ所が開く
  const { query: chosen, change } = useQuery();
  const date = chosen.get("date");
  const venue = chosen.get("venue");
  const days = groupRaces(races);
  // 選んだものが消えたら（読み直しなど）、先頭を表示する
  const day = days.find((x) => x.date === date) ?? days[0];
  const place = day?.venues.find((x) => x.venue === venue) ?? day?.venues[0];
  const query = day && place ? new URLSearchParams({ date: day.date, venue: place.venue }).toString() : "";

  return (
    <section>
      <h2>レース</h2>
      {day && place && (
        <>
          <Choice
            label="日付"
            items={days.map((x) => ({ key: x.date, text: japaneseDate(x.date) }))}
            selected={day.date}
            onSelect={(key) => change("replace", { date: key })}
          />
          <Choice
            label="競馬場"
            items={day.venues.map((x) => ({ key: x.venue, text: `${x.venue}（${x.races.length}）` }))}
            selected={place.venue}
            onSelect={(key) => change("replace", { venue: key })}
          />
          <p className="row">
            <a href={`/api/races/day.md?${query}`} download>
              {japaneseDate(day.date)} {place.venue}の出馬表をまとめてMarkdownで保存（{place.races.length}
              レース）
            </a>
            <a href={`/api/races/results.md?${query}`} download>
              レース結果をMarkdownで保存（結果あり {place.races.filter((race) => race.has_result).length}
              レース）
            </a>
          </p>
          <DataTable headers={["レース", "発走", "条件", "頭数", "未取得", "状態"]}>
            {place.races.map((race) => (
              <tr key={race.id}>
                <td>
                  <Link href={`/races/${race.id}`}>
                    {race.venue}
                    {race.number}R {race.name}
                  </Link>
                </td>
                <td>{race.start_time}</td>
                <td>{race.course}</td>
                <td>{race.runners}</td>
                <td>{race.missing}</td>
                <td>{stateOf(race)}</td>
              </tr>
            ))}
          </DataTable>
        </>
      )}
      {races.length === 0 && (
        <p className="sub">まだレースがありません。下の「JRAから集める」で集めてください。</p>
      )}
    </section>
  );
}
