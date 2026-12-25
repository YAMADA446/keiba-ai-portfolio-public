import { yen } from "@/lib/format";
import type { Prediction, RaceResult, TrifectaPlan } from "@/lib/types";

import { DataTable } from "../DataTable";
import { Section } from "../Section";

function SkipReason({ plan }: { plan: TrifectaPlan }) {
  return plan.skip ? <p className="err">見送り：{plan.skip_reason}</p> : null;
}

/** 印と買い目。レースの画面で、いちばん上に出す */
export function BetSection({ prediction, result }: { prediction: Prediction; result: RaceResult | null }) {
  const { plan, volatility } = prediction;
  const nameOf = (umaban: number) => prediction.scored.find((x) => x.umaban === umaban)?.name ?? "";
  return (
    <section>
      <h2>印と買い目</h2>
      <p className="marks">
        {Object.entries(prediction.marks)
          .filter(([, numbers]) => numbers.length > 0)
          .map(([mark, numbers]) => (
            <span key={mark}>
              <span className={mark === "◎" ? "mark honmei" : "mark"}>{mark}</span>{" "}
              {numbers.map((number) => `${number} ${nameOf(number)}`).join("、")}
            </span>
          ))}
      </p>
      {result && (
        <p>
          結果 <b>{result.outcome.order.join("-")}</b>（3連単 {yen(result.outcome.trifecta_payout)}）
        </p>
      )}
      <p>
        自信度 <b>{plan.confidence}</b>（{plan.confidence_reason}）
        {volatility && (
          <>
            ／波乱度 <b>{volatility.level}</b>
          </>
        )}
      </p>
      <SkipReason plan={plan} />
      <p className="sub">
        ◎を軸にした基本形です。「1日の予想」では、これとは別に、10万円以上を狙う組を買います。
      </p>
      <DataTable headers={["形", "1着", "2着", "3着", "点数", "金額"]}>
        {plan.groups.map((group) => (
          <tr key={group.label + group.first.join()}>
            <td>{group.label}</td>
            <td>{group.first.join(",")}</td>
            <td>{group.second.join(",")}</td>
            <td>{group.third.join(",")}</td>
            <td>{group.points}</td>
            <td>{yen(group.amount)}</td>
          </tr>
        ))}
        <tr>
          <td colSpan={4}>
            <b>合計</b>
          </td>
          <td>
            <b>{plan.points}</b>
          </td>
          <td>
            <b>{yen(plan.amount)}</b>
          </td>
        </tr>
      </DataTable>
      {plan.stars.map((star) => (
        <p key={star.umaban}>
          ★ {star.umaban} {nameOf(star.umaban)}：評価{star.rank}位／{star.popularity}番人気
        </p>
      ))}
      {plan.warnings.map((warning) => (
        <p className="sub" key={warning}>
          注意：{warning}
        </p>
      ))}
      {volatility && (
        <ul>
          {[...volatility.reasons, ...volatility.favorite_concerns, ...volatility.longshot_scenarios].map(
            (text) => (
              <li key={text}>{text}</li>
            ),
          )}
          <li>方針：{volatility.policy}</li>
        </ul>
      )}
    </section>
  );
}

export function FormulaSection({ plan }: { plan: TrifectaPlan }) {
  return (
    <Section
      title="参考：これまでの計算式の買い目"
      summary={plan.skip ? "見送り" : `${plan.points}点`}
      folded
    >
      <p className="sub">過去5走だけで計算した順位を使い、同じ型で作っています。</p>
      <SkipReason plan={plan} />
      <DataTable>
        {plan.groups.map((group) => (
          <tr key={group.label + group.first.join()}>
            <td>{group.label}</td>
            <td>{[group.first, group.second, group.third].map((x) => x.join(",")).join(" → ")}</td>
            <td>{group.points}点</td>
          </tr>
        ))}
      </DataTable>
    </Section>
  );
}
