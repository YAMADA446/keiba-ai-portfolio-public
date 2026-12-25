"use client";

import { Fragment, useState } from "react";

import type { Prediction } from "@/lib/types";

import { DataTable } from "../DataTable";
import { Waku } from "../Waku";

const COLUMNS = ["馬場", "コース", "距離", "斤量", "血統", "騎手", "展開枠", "格", "調教"];

function marksOf(prediction: Prediction, umaban: number) {
  const marks = Object.entries(prediction.marks)
    .filter(([, numbers]) => numbers.includes(umaban))
    .map(([mark]) => mark);
  if (prediction.plan.stars.some((star) => star.umaban === umaban)) marks.push("★");
  if (prediction.plan.thin_popular.includes(umaban)) marks.push("人気薄");
  return marks;
}

function Marks({ marks }: { marks: string[] }) {
  return marks.map((mark, index) => (
    <span key={mark}>
      {index > 0 && " "}
      <span className={mark === "◎" ? "mark honmei" : "mark"}>{mark}</span>
    </span>
  ));
}

function formulaRank(prediction: Prediction, umaban: number) {
  const row = prediction.formula.find((x) => x.umaban === umaban);
  return row ? `${row.rank}位（${row.total}）` : "—";
}

interface Props {
  prediction: Prediction;
  runners?: { umaban: number; waku: number | null }[];
}

export function ScoreTable({ prediction, runners = [] }: Props) {
  const wakuOf = (umaban: number) => runners.find((x) => x.umaban === umaban)?.waku;
  // 根拠は長いので、行ごとに開いて読む
  const [opened, setOpened] = useState<number[]>([]);
  const toggle = (umaban: number) =>
    setOpened(opened.includes(umaban) ? opened.filter((x) => x !== umaban) : [...opened, umaban]);
  const every = prediction.scored.map((horse) => horse.umaban);
  const allOpen = every.every((umaban) => opened.includes(umaban));
  const columns = COLUMNS.filter((column) => prediction.scored[0].cells[column]);
  const headers = ["順位", "印", "馬番", "馬名", ...columns, "合計", "計算式の順位", "脚質", "根拠"];
  return (
    <section>
      <h2>評価表（確定済み）</h2>
      <div className="row">
        <button className="s" onClick={() => setOpened(allOpen ? [] : every)}>
          {allOpen ? "根拠を全部閉じる" : "根拠を全部開く"}
        </button>
      </div>
      <DataTable headers={headers}>
        {prediction.scored.map((horse) => {
          const cancelled = prediction.cancelled.includes(horse.umaban);
          return (
            <Fragment key={horse.umaban}>
              <tr className={cancelled ? "skip" : ""}>
                <td>{horse.rank}</td>
                <td>
                  <Marks marks={marksOf(prediction, horse.umaban)} />
                </td>
                <td>
                  <Waku umaban={horse.umaban} waku={wakuOf(horse.umaban)} />
                </td>
                <td>
                  {horse.name}
                  {cancelled && "（取消）"}
                </td>
                {columns.map((column) => (
                  <td key={column} title={horse.cells[column].note}>
                    {horse.cells[column].score}
                    {horse.cells[column].estimated && "推"}
                  </td>
                ))}
                <td>
                  <b>{horse.total}</b>
                </td>
                <td>{formulaRank(prediction, horse.umaban)}</td>
                <td>{horse.style}</td>
                <td>
                  <button
                    className="s small"
                    aria-expanded={opened.includes(horse.umaban)}
                    aria-label={`${horse.umaban} ${horse.name}の根拠`}
                    onClick={() => toggle(horse.umaban)}
                  >
                    {opened.includes(horse.umaban) ? "閉じる" : "読む"}
                  </button>
                </td>
              </tr>
              {opened.includes(horse.umaban) && (
                <tr className="reason">
                  <td colSpan={headers.length}>
                    <b>
                      {horse.umaban} {horse.name}
                    </b>
                    ：{horse.reason}
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </DataTable>
    </section>
  );
}
