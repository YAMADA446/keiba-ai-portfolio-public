import { yen } from "@/lib/format";
import { useEntered } from "@/lib/hooks";
import { toggleLine } from "@/lib/saved";
import { isEntered, progressOf, ticketKey } from "@/lib/tickets";
import type { CardRunner, DayItem } from "@/lib/types";

import { Kpi } from "../Kpi";
import { TicketCard } from "./TicketCard";

interface Props {
  planId: number;
  item: DayItem;
  unit: number;
  runners: CardRunner[];
  cancelled: number[];
}

/** 1レースの買い目を1件ずつ見せ、どこまで入力したかの印を付ける。印はこのブラウザにだけ残す */
export function TicketEntry({ planId, item, unit, runners, cancelled }: Props) {
  const [entered, setEntered] = useEntered(planId, item.id);
  const { done, count, donePoints, points } = progressOf(item.tickets, entered);
  const clear = () => {
    if (confirm("このレースのチェックを全部外しますか？")) setEntered("");
  };
  return (
    <>
      <section>
        <h2>どこまで入力したか</h2>
        <div aria-live="polite">
          <Kpi
            items={[
              ["入力した買い目", `${count}件中 ${done}件`],
              ["入力した点数", `${points}点中 ${donePoints}点`],
              ["入力した金額", yen(donePoints * unit)],
              ["このレースの合計", yen(points * unit)],
            ]}
          />
          {done === count && (
            <p>
              <b>✓ 全部にチェックが付きました。</b>
              ネット投票の画面でも、{points}点・{yen(points * unit)}になっているか確かめてください。
            </p>
          )}
        </div>
        <p className="sub">
          チェックは入力の目印です。投票や購入の記録にはなりません。このブラウザにだけ残ります。
        </p>
        {done > 0 && (
          <button className="s" onClick={clear}>
            チェックを全部外す
          </button>
        )}
      </section>
      <section>
        <h2>買い目（全{count}件）</h2>
        <ol className="entry-list">
          {item.tickets.map((ticket, i) => (
            <TicketCard
              key={ticketKey(ticket)}
              ticket={ticket}
              order={i + 1}
              unit={unit}
              runners={runners}
              cancelled={cancelled}
              done={isEntered(ticket, entered)}
              onToggle={() => setEntered(toggleLine(entered, ticketKey(ticket)))}
            />
          ))}
        </ol>
      </section>
    </>
  );
}
