"use client";

import { api } from "@/lib/api";
import { type Run, useRaceDay } from "@/lib/hooks";

export function CollectSection({ run, busy }: { run: Run; busy: boolean }) {
  const [date, setDate] = useRaceDay();
  const disabled = busy || !date;
  return (
    <section>
      <h2>JRAから集める</h2>
      <p className="sub">
        その日に開催する全競馬場の、全レースを集めます。馬番の発表後に使えます（土曜分は金曜10時、日曜分は土曜10時ごろ）。
        JRAに負担をかけないよう、ゆっくり読みます。
      </p>
      <div className="row">
        <label>
          日付
          <input type="date" value={date ?? ""} onChange={(e) => setDate(e.target.value)} />
        </label>
        <button disabled={disabled} onClick={() => run(() => api("/days/collect", "POST", { date }))}>
          この日の全レースを集める
        </button>
        <button
          className="s"
          disabled={disabled}
          onClick={() => run(() => api("/days/collect", "POST", { date, refresh: true }))}
        >
          集め直す
        </button>
        <button
          className="s"
          disabled={disabled}
          onClick={() => run(() => api("/days/results", "POST", { date }))}
        >
          この日の結果を集める
        </button>
      </div>
    </section>
  );
}
