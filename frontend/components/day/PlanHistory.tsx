import { planLabel, splitPlans } from "@/lib/plans";
import type { DayPlanSummary } from "@/lib/types";

import { Section } from "../Section";

interface Props {
  plans: DayPlanSummary[];
  selected: number | null;
  onOpen: (id: number) => void;
  /** 予想を開いているときは閉じておき、買い目を上に出す */
  folded: boolean;
}

/** これまでの予想。前日・当日（と、これからの日）はボタン、それより前は「過去予想」にまとめる */
export function PlanHistory({ plans, selected, onOpen, folded }: Props) {
  const { recent, past } = splitPlans(plans, new Date());
  if (plans.length === 0) return null;
  return (
    <Section title="これまでの予想" summary={`ほかの予想を開く（全部で${plans.length}件）`} folded={folded}>
      {recent.length > 0 ? (
        <div className="row">
          {recent.map((plan) => (
            <button
              key={plan.id}
              className="s"
              aria-pressed={plan.id === selected}
              onClick={() => onOpen(plan.id)}
            >
              {plan.id === selected && "✓ "}
              {planLabel(plan)}
            </button>
          ))}
        </div>
      ) : (
        <p className="sub">前日・当日の予想はありません。</p>
      )}
      {past.length > 0 && (
        <div className="row">
          <label>
            過去予想
            <select
              value={past.some((plan) => plan.id === selected) ? String(selected) : ""}
              onChange={(e) => onOpen(Number(e.target.value))}
            >
              <option value="" disabled>
                選んでください（{past.length}件）
              </option>
              {past.map((plan) => (
                // 同じ日・同じAIの予想が並ぶので、番号で見分ける
                <option key={plan.id} value={plan.id}>
                  {planLabel(plan)} #{plan.id}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
    </Section>
  );
}
