"use client";

import Link from "next/link";

import { combination, japaneseDate, orMissing, yen } from "@/lib/format";
import { useFetched } from "@/lib/hooks";
import type { ResultDetail } from "@/lib/types";

import { DataTable } from "../DataTable";
import { ErrorMessage } from "../ErrorMessage";

const HEADERS = ["着順", "馬番", "馬名", "性齢", "斤量", "騎手", "馬体重", "人気", "単勝オッズ"];

const placeText = (place: string | null) => (place && /^\d+$/.test(place) ? `${place}着` : orMissing(place));

/** 1レースの結果。着順・払戻・取消 */
export function ResultDetailView({ id }: { id: string }) {
  const { data, error } = useFetched<ResultDetail>(`/past/results/${encodeURIComponent(id)}`);
  if (!data) return error ? <ErrorMessage message={error} /> : <p>読み込み中…</p>;
  const summary = [
    data.surface && `${data.surface}${orMissing(data.distance, "m")} ${data.direction ?? ""}`.trim(),
    data.class_name,
    data.grade,
    data.weight_rule,
    data.start_time && `${data.start_time}発走`,
    `天気 ${orMissing(data.weather)}`,
    `馬場 ${orMissing(data.going)}`,
    data.starters !== null && `${data.starters}頭`,
  ].filter(Boolean);
  const nameless = data.runners.some((runner) => runner.name === null);
  return (
    <>
      <section>
        <h2>
          {japaneseDate(data.date)} {data.venue}
          {data.number}R {orMissing(data.name)}
        </h2>
        <p className="sub">{summary.join("／")}</p>
        {data.race_id !== null && (
          <p className="links">
            <Link href={`/cards?open=${data.race_id}`}>出馬表を見る</Link>
            <Link href={`/races/${data.race_id}`}>予想と買い目を見る</Link>
          </p>
        )}
        <DataTable headers={HEADERS}>
          {data.runners.map((runner, index) => (
            <tr key={runner.umaban ?? `row-${index}`}>
              <td>{placeText(runner.place)}</td>
              <td>{orMissing(runner.umaban)}</td>
              <td>{orMissing(runner.name)}</td>
              <td>{orMissing(runner.sex && runner.age !== null ? `${runner.sex}${runner.age}` : null)}</td>
              <td>{orMissing(runner.weight, "kg")}</td>
              <td>{orMissing(runner.jockey)}</td>
              <td>{orMissing(runner.body_weight, "kg")}</td>
              <td>{orMissing(runner.pop, "番人気")}</td>
              <td>{orMissing(runner.odds, "倍")}</td>
            </tr>
          ))}
        </DataTable>
        <p>
          取消・除外：
          {data.cancelled.map((x) => [x.umaban, x.name].filter(Boolean).join(" ")).join("、") || "なし"}
        </p>
        {!data.complete && (
          <p className="sub">
            出馬表と一緒に集めた結果なので、3着までです。馬体重・人気・オッズは集めていません。
          </p>
        )}
        {data.complete && nameless && (
          <p className="sub">このレースは、馬名をまだ集めていません。馬番で確かめてください。</p>
        )}
      </section>
      <section>
        <h2>払戻（100円あたり）</h2>
        {data.payouts.length === 0 ? (
          <p className="sub">未取得</p>
        ) : (
          <DataTable headers={["券種", "組番", "払戻"]}>
            {data.payouts.map(({ type, combo, yen: amount }) => (
              <tr key={`${type}-${combo}`}>
                <td>{type}</td>
                <td>{combination(type, combo.split("-").map(Number))}</td>
                <td>{yen(amount)}</td>
              </tr>
            ))}
          </DataTable>
        )}
      </section>
    </>
  );
}
