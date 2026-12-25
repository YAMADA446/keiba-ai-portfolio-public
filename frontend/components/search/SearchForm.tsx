import { useState } from "react";

import { japaneseDate } from "@/lib/format";
import { type Condition, withChosen } from "@/lib/search";
import type { SearchPage } from "@/lib/types";

import { PayoutInput } from "./PayoutInput";

interface Props {
  /** この画面で使う条件 */
  fields: readonly Condition[];
  options: SearchPage<unknown>["options"];
  chosen: Record<Condition, string>;
  onChange: (key: Condition, value: string) => void;
  onClear: () => void;
}

/** 年 → 月 → 開催日 → 会場 → レース の順に絞り込む欄 */
export function SearchForm({ fields, options, chosen, onChange, onClear }: Props) {
  const [cleared, setCleared] = useState(0);
  const clear = () => {
    setCleared(cleared + 1); // 打ちかけの金額も消す
    onClear();
  };
  const select = (key: Condition, label: string, values: string[], text: (value: string) => string) => (
    <label>
      {label}
      {/* 選択肢の文字が欄の名前に混ざらないよう、名前を付ける */}
      <select aria-label={label} value={chosen[key]} onChange={(e) => onChange(key, e.target.value)}>
        <option value="">すべて</option>
        {withChosen(values, chosen[key]).map((value) => (
          <option key={value} value={value}>
            {text(value)}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="row" role="search" aria-label="レースの検索">
      {select("year", "年", options.years.map(String), (year) => `${year}年`)}
      {select("month", "月", options.months.map(String), (month) => `${month}月`)}
      {select("date", "開催日", options.dates, japaneseDate)}
      {select("venue", "会場", options.venues, (venue) => venue)}
      {fields.includes("number") &&
        select("number", "レース", options.numbers.map(String), (number) => `${number}R`)}
      {fields.includes("payout") && (
        <PayoutInput key={cleared} value={chosen.payout} onChange={(value) => onChange("payout", value)} />
      )}
      <button className="s" disabled={!Object.values(chosen).some(Boolean)} onClick={clear}>
        条件を消す
      </button>
    </div>
  );
}
