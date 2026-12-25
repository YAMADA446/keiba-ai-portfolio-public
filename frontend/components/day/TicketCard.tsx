import { yen } from "@/lib/format";
import { ticketRows } from "@/lib/tickets";
import type { BetTicket, CardRunner } from "@/lib/types";

import { Waku } from "../Waku";

interface Props {
  ticket: BetTicket;
  /** 上から何件目か */
  order: number;
  unit: number;
  /** 馬名と枠。まだ読めていなければ空で、番号だけを出す */
  runners: CardRunner[];
  cancelled: number[];
  done: boolean;
  onToggle: () => void;
}

/** 買い目1件。着順ごとに行を分け、番号を大きく出す */
export function TicketCard({ ticket, order, unit, runners, cancelled, done, onToggle }: Props) {
  return (
    <li className={done ? "entry done" : "entry"}>
      <h3>
        <span className="sub">{order}件目</span>
        {ticket.type} {ticket.form}
        <span className="price">
          {ticket.points}点 × {yen(unit)} ＝ {yen(ticket.points * unit)}
        </span>
      </h3>
      <dl>
        {ticketRows(ticket).map(({ label, numbers }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {numbers.map((number, i) =>
                ticket.type === "枠連" ? (
                  <span key={i} className="horse">
                    <b>{number}</b>
                  </span>
                ) : (
                  <Horse
                    key={number}
                    umaban={number}
                    runner={runners.find((runner) => runner.umaban === number)}
                    cancelled={cancelled.includes(number)}
                  />
                ),
              )}
            </dd>
          </div>
        ))}
      </dl>
      <label className="ck">
        <input type="checkbox" checked={done} onChange={onToggle} />
        {done ? "入力済み" : "入力したらチェック"}
        <span className="sub">（{order}件目）</span>
      </label>
    </li>
  );
}

function Horse({ umaban, runner, cancelled }: { umaban: number; runner?: CardRunner; cancelled: boolean }) {
  return (
    <span className="horse">
      {runner?.waku ? <Waku umaban={umaban} waku={runner.waku} /> : <b>{umaban}</b>}
      <span>
        {runner?.name}
        {cancelled && <b className="err">（取消）</b>}
      </span>
    </span>
  );
}
