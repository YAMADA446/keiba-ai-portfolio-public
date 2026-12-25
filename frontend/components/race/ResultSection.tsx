"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { numbersIn, parseYen } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { RaceResult } from "@/lib/types";

/** 空なら0円。読めない文字は、0円にせず止める */
function toAmount(label: string, text: string): number {
  const amount = text.trim() === "" ? 0 : parseYen(text);
  if (amount === null) throw new Error(`${label}は、数字で入れてください`);
  return amount;
}

const initialForm = (result: RaceResult | null) => ({
  order: result?.outcome.order.join("-") ?? "",
  payout100: String(result?.outcome.trifecta_payout ?? ""),
  cancelled: result?.outcome.cancelled.join(",") ?? "",
  stake: String(result?.actual_stake ?? ""),
  payout: String(result?.actual_payout ?? ""),
  refund: String(result?.actual_refund ?? ""),
  note: result?.note ?? "",
});

type Form = ReturnType<typeof initialForm>;

interface Props {
  raceId: number;
  result: RaceResult | null;
  run: Run;
}

export function ResultSection({ raceId, result, run }: Props) {
  const [form, setForm] = useState<Form>(() => initialForm(result));
  const set = (key: keyof Form, value: string) => setForm({ ...form, [key]: value });
  const input = (key: keyof Form, label: string, placeholder = "") => (
    <label>
      {label}
      <input value={form[key]} placeholder={placeholder} onChange={(e) => set(key, e.target.value)} />
    </label>
  );
  const save = () =>
    run(async () =>
      api(`/races/${raceId}/result`, "PUT", {
        outcome: {
          order: numbersIn(form.order),
          trifecta_payout: toAmount("3連単の配当", form.payout100),
          cancelled: numbersIn(form.cancelled),
        },
        actual_stake: toAmount("実際の購入額", form.stake),
        actual_payout: toAmount("実際の払戻", form.payout),
        actual_refund: toAmount("実際の返還", form.refund),
        note: form.note,
      }),
    );
  return (
    <section>
      <h2>結果を入れる</h2>
      <div className="row">
        {input("order", "1〜3着の馬番", "15-16-2")}
        {input("payout100", "3連単の配当（円）")}
        {input("cancelled", "取消・除外")}
      </div>
      <div className="row">
        {input("stake", "実際の購入額")}
        {input("payout", "実際の払戻")}
        {input("refund", "実際の返還")}
      </div>
      <label>
        反省
        <textarea value={form.note} onChange={(e) => set("note", e.target.value)} />
      </label>
      <div className="row">
        <button onClick={save}>結果を保存</button>
      </div>
    </section>
  );
}
