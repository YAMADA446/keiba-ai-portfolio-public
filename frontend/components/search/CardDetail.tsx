"use client";

import Link from "next/link";

import { japaneseDate, orMissing } from "@/lib/format";
import { useFetched } from "@/lib/hooks";
import type { CardRun, RaceDetail } from "@/lib/types";

import { DataTable } from "../DataTable";
import { ErrorMessage } from "../ErrorMessage";
import { Waku } from "../Waku";

const BACK = ["前走", "2走前", "3走前", "4走前", "5走前"];
const HEADERS = [
  ...["馬番", "馬名", "性齢", "斤量", "騎手", "騎手の勝率", "父", "母の父", "間隔", "前走の馬体重"],
  ...BACK,
];

const placeText = (place: string) => (/^\d+$/.test(place) ? `${place}着` : orMissing(place));

function RunCell({ run }: { run: CardRun | undefined }) {
  if (!run) return <td>なし</td>;
  return (
    <td title={japaneseDate(`${run.date} ${run.race_name}`)}>
      <b>{placeText(run.place)}</b> {run.venue}
      {run.surface}
      {run.distance ?? ""} {run.going}
    </td>
  );
}

/** 1レースの出馬表。採点の前にも見る画面なので、人気とオッズは出さない */
export function CardDetail({ id }: { id: string }) {
  const { data, error } = useFetched<RaceDetail>(`/races/${encodeURIComponent(id)}`);
  if (!data) return error ? <ErrorMessage message={error} /> : <p>読み込み中…</p>;
  const { race } = data;
  const result = new URLSearchParams({
    open: `${race.date.replaceAll("-", "")}_${race.venue}${race.number}R`,
  });
  const summary = [
    `${race.surface}${race.distance}m ${race.direction}`,
    race.class_name,
    race.weight_rule,
    race.start_time && `${race.start_time}発走`,
    `${race.runners.length}頭`,
  ].filter(Boolean);
  return (
    <section>
      <h2>
        {japaneseDate(race.date)} {race.venue}
        {race.number}R {race.name}
      </h2>
      <p className="sub">{summary.join("／")}</p>
      <p className="links">
        <Link href={`/races/${data.id}`}>予想と買い目を見る</Link>
        {data.result && <Link href={`/results?${result}`}>レース結果を見る</Link>}
        <a href={`/api/races/${data.id}.md`} download>
          Markdownで保存
        </a>
      </p>
      <DataTable headers={HEADERS}>
        {race.runners.map((runner) => (
          <tr key={runner.umaban} className={runner.cancelled ? "skip" : ""}>
            <td>
              <Waku umaban={runner.umaban} waku={runner.waku} />
            </td>
            <td>
              {runner.name}
              {runner.cancelled && "（取消）"}
            </td>
            <td>
              {runner.sex}
              {runner.age}
            </td>
            <td>{orMissing(runner.weight, "kg")}</td>
            <td>{runner.jockey}</td>
            <td>{orMissing(runner.jockey_rate, "%")}</td>
            <td>{runner.sire}</td>
            <td>{runner.damsire}</td>
            <td>{runner.recent.length === 0 ? "—" : orMissing(runner.interval_days, "日")}</td>
            <td>{runner.recent.length === 0 ? "—" : orMissing(runner.prev_body_weight, "kg")}</td>
            {BACK.map((label, index) => (
              <RunCell key={label} run={runner.recent[index]} />
            ))}
          </tr>
        ))}
      </DataTable>
    </section>
  );
}
