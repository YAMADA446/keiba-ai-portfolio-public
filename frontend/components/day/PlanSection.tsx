"use client";

import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { chanceText, combination, dateTime, japaneseDate, oddsText, payoutRange, yen } from "@/lib/format";
import { byRaceOrder, extraBudget, groupBySkipReason, OVER_BUDGET, splitBySkip } from "@/lib/races";
import { type Run, useEntered } from "@/lib/hooks";
import { progressOf } from "@/lib/tickets";
import type { DayItem, DayPlan, RaceTicketOdds, TicketOdds, Win5 } from "@/lib/types";

import { Choice } from "../Choice";
import { DataTable } from "../DataTable";
import { Kpi } from "../Kpi";
import { GoingStatusView } from "./GoingStatusView";

const MOVING = ["収集", "採点", "オッズ"];
const RACE_HEADERS = ["レース", "発走", "◎", "自信度", "10万円以上の見込み"];
const BUY_HEADERS = [...RACE_HEADERS, "買い目", "点数", "金額"];
const SKIP_HEADERS = RACE_HEADERS;
/** 見送りの表を、最初から開いておくレースの数。多いときは、理由と数だけを出す */
const OPEN_UP_TO = 5;

export const isMoving = (plan: DayPlan | null) => plan !== null && MOVING.includes(plan.stage);

interface Props {
  plan: DayPlan;
  run: Run;
  onRestart: () => void;
}

export function PlanSection({ plan, run, onRestart }: Props) {
  const { bets } = plan;
  return (
    <section>
      <h2>
        {japaneseDate(plan.date)}の買い目（{plan.config.style}）
      </h2>
      <p aria-live="polite">
        <b>{plan.locked ? "確定済み" : plan.stage}</b>
        {!plan.locked && `：${plan.message}`}
      </p>
      <PlanActions plan={plan} run={run} onRestart={onRestart} />
      {plan.going && !isMoving(plan) && <GoingStatusView going={plan.going} />}
      {plan.ticket_odds && <OddsStatus ticketOdds={plan.ticket_odds} />}
      {plan.missing.length > 0 && (
        <details>
          <summary className="err">集められなかったレースが{plan.missing.length}件あります</summary>
          <ul>
            {plan.missing.map((race) => (
              <li key={race.label}>
                {race.label}：{race.error}
              </li>
            ))}
          </ul>
        </details>
      )}
      <Kpi
        items={[
          ["買う合計", yen(bets.total)],
          ["残りの予算", yen(bets.left)],
          ["1点の金額", yen(bets.unit)],
          ["買うレース", bets.items.filter((item) => !item.skip).length],
        ]}
      />
      {bets.win5 && <Win5Line win5={bets.win5} />}
      {bets.items.length > 0 ? (
        <ItemTabs
          planId={plan.id}
          items={bets.items}
          left={bets.left}
          unit={bets.unit}
          odds={plan.ticket_odds}
        />
      ) : (
        <p className="sub">まだレースがありません。</p>
      )}
    </section>
  );
}

function PlanActions({ plan, run, onRestart }: Props) {
  const post = (path: string, body?: unknown) => run(() => api(path, "POST", body));
  const lock = () => {
    if (confirm("この買い目で確定しますか？確定すると変えられません。")) post(`/plans/${plan.id}/lock`);
  };
  const restart = () => {
    const message = [
      `${japaneseDate(plan.date)}の予想を、最初からやり直しますか？`,
      "・発走前のレースを、今のプロンプトですべて採点し直します（AIの枠を使います）",
      "・集めた出馬表はそのまま使い、足りないレースだけ集めます",
      plan.locked
        ? "・確定した買い目は変えず、新しい予想として作ります"
        : "・今の買い目は、新しい採点とオッズで置き換わります（前の採点は記録に残ります）",
    ].join("\n");
    if (confirm(message)) onRestart();
  };
  const refreshGoing = () => {
    const races = plan.going?.tracks.reduce((sum, track) => sum + track.races, 0) ?? 0;
    const message = [
      "発表中の馬場と、オッズを取り直しますか？",
      `・馬場が変わったレースと、採点がないレースを、AIで採点します（AIの枠を使います。最大で${races}レース）`,
      "・前の採点は記録に残り、買い目は新しい採点とオッズで作り直します",
    ].join("\n");
    if (confirm(message)) post(`/plans/${plan.id}/going`);
  };
  return (
    <div className="row">
      {isMoving(plan) && (
        <button className="s" onClick={() => post(`/plans/${plan.id}/stop`)}>
          止める
        </button>
      )}
      {plan.stage === "停止" && <button onClick={() => post(`/plans/${plan.id}/resume`)}>再開</button>}
      {plan.stage === "完了" && !plan.locked && (
        <>
          <button className="s" onClick={refreshGoing}>
            馬場とオッズを取り直す
          </button>
          <button className="s" onClick={() => post("/days/odds", { date: plan.date })}>
            オッズと取消を取り直す
          </button>
          <button onClick={lock}>この買い目で確定する</button>
        </>
      )}
      {plan.locked && (
        <>
          {hasTrifecta(plan) && (
            <button
              className="s"
              disabled={fetchingOdds(plan)}
              onClick={() => post(`/plans/${plan.id}/odds`)}
            >
              買い目のオッズを取得
            </button>
          )}
          <button className="s" onClick={() => post("/days/results", { date: plan.date })}>
            結果を集める
          </button>
        </>
      )}
      {!isMoving(plan) && (
        <button className="s" onClick={restart}>
          最初からやり直す
        </button>
      )}
      {plan.locked && <Link href={`/video?plan=${plan.id}`}>解説動画を作る・見る</Link>}
    </div>
  );
}

/** オッズを取れる買い目があるか。WIN5は、組ごとのオッズが発表されない */
const hasTrifecta = (plan: DayPlan) =>
  plan.bets.items.some((item) => !item.skip && item.lines.some((line) => line.type === "3連単"));

const fetchingOdds = (plan: DayPlan) => ["待ち", "処理中"].includes(plan.ticket_odds?.job?.status ?? "");

/** 買い目のオッズの取得の様子。取得を頼むまでは何も出さない */
function OddsStatus({ ticketOdds: { job } }: { ticketOdds: TicketOdds }) {
  if (job?.status === "失敗") return <p className="err">買い目のオッズ：{job.error}</p>;
  if (job?.status === "待ち" || job?.status === "処理中")
    return <p className="sub">買い目のオッズを取得しています… {job.progress}</p>;
  return null;
}

function Win5Line({ win5 }: { win5: Win5 }) {
  const legs = win5.legs.map(([venue, number], i) => `${venue}${number}R［${win5.picks[i]?.join(",")}］`);
  return (
    <p>
      <b>WIN5</b>：
      {win5.skip
        ? `見送り（${win5.skip_reason}）`
        : `${win5.points}点 ${yen(win5.amount)}　${legs.join("　")}`}
    </p>
  );
}

type Tab = "buy" | "skip";

interface ItemTabsProps {
  planId: number;
  items: DayItem[];
  left: number;
  unit: number;
  odds: TicketOdds | null;
}

/** 買うレースと見送るレースを、タブで分けて見せる */
function ItemTabs({ planId, items, left, unit, odds }: ItemTabsProps) {
  const { buy, skip } = splitBySkip(byRaceOrder(items));
  const [chosen, setChosen] = useState<Tab | null>(null);
  // 選ぶ前は、買うレースがあれば「買う」を開く
  const tab: Tab = chosen ?? (buy.length > 0 ? "buy" : "skip");
  return (
    <>
      <Choice
        label="表示"
        items={[
          { key: "buy", text: `買う（${buy.length}レース）` },
          { key: "skip", text: `見送り（${skip.length}レース）` },
        ]}
        selected={tab}
        onSelect={(key) => setChosen(key as Tab)}
      />
      {tab === "buy" ? (
        <DataTable headers={BUY_HEADERS}>
          {buy.map((item) => (
            <BuyRow key={item.id} planId={planId} item={item} unit={unit} odds={odds?.races[item.id]} />
          ))}
        </DataTable>
      ) : (
        groupBySkipReason(skip).map((group) => (
          <SkipGroup key={group.reason} reason={group.reason} items={group.items} left={left} />
        ))
      )}
      {tab === "buy" && buy.length === 0 && <p className="sub">買うレースはありません。</p>}
      {tab === "skip" && skip.length === 0 && <p className="sub">見送るレースはありません。</p>}
    </>
  );
}

function RaceCells({ item }: { item: DayItem }) {
  return (
    <>
      <td className="name">
        <Link href={`/races/${item.id}`}>
          {item.venue}
          {item.number}R {item.name}
        </Link>
      </td>
      <td>{item.start_time}</td>
      <td>{item.honmei ?? "—"}</td>
      <td>{item.honmei ? item.confidence : "—"}</td>
      <td>{chanceText(item.chance)}</td>
    </>
  );
}

interface BuyRowProps {
  planId: number;
  item: DayItem;
  unit: number;
  odds?: RaceTicketOdds;
}

function BuyRow({ planId, item, unit, odds }: BuyRowProps) {
  const range = odds && payoutRange(odds.odds, unit);
  const [entered] = useEntered(planId, item.id);
  const { done, count } = progressOf(item.tickets, entered);
  return (
    <tr>
      <RaceCells item={item} />
      <td className="w">
        <Link href={`/day/${planId}/${item.id}`}>
          <b>買い目を大きく見る</b>（入力済み {done}/{count}）
        </Link>
        {item.note && <div className="sub">{item.note}</div>}
        {item.expected && item.expected.length > 0 && (
          <div className="sub">予想配当：{item.expected.map(yen).join("〜")}（単勝オッズからの計算）</div>
        )}
        {item.tickets.map((ticket) => (
          <div key={ticket.type + ticket.form + ticket.label}>
            <b>{ticket.type}</b> {ticket.form}　{ticket.label}（{ticket.points}点）
          </div>
        ))}
        {odds && (
          <div className="sub">
            当たったときの払戻の目安：{range ?? "未取得"}（{odds.as_of || "時刻は未取得"}・
            {dateTime(odds.fetched)} 取得。発売中は変わります）
          </div>
        )}
        <details>
          <summary className="sub">{odds ? "個別の買い目とオッズ" : "個別の買い目"}</summary>
          {item.lines.map((line) => (
            <div key={line.type + line.label}>
              <b>{line.type}</b>（{line.label}）
              {line.combos
                .map(
                  (numbers) =>
                    combination(line.type, numbers) +
                    (odds && line.type === "3連単" ? `（${oddsText(odds.odds, numbers)}）` : ""),
                )
                .join("、")}
            </div>
          ))}
        </details>
      </td>
      <td>{item.points}</td>
      <td>{yen(item.amount)}</td>
    </tr>
  );
}

/** 同じ理由で見送ったレース。数が多いときは閉じておく */
function SkipGroup({ reason, items, left }: { reason: string; items: DayItem[]; left: number }) {
  return (
    <>
      {reason === OVER_BUDGET && (
        <p className="sub">
          予算を超えた{items.length}レースも全部買うには、予算があと{yen(extraBudget(items, left))}必要です。
        </p>
      )}
      <details open={items.length <= OPEN_UP_TO}>
        <summary>
          <b>{reason}</b>（{items.length}レース）
        </summary>
        <DataTable headers={SKIP_HEADERS}>
          {items.map((item) => (
            <tr key={item.id} className="skip">
              <RaceCells item={item} />
            </tr>
          ))}
        </DataTable>
      </details>
    </>
  );
}
