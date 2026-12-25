import type { BetTicket } from "./types";

/** 着順どおりに当てる券種（backend の daybets.ORDERED と同じ） */
const ORDERED = ["馬単", "3連単"];

/** 買い目の1行。「1着（軸）」と、そこに入れる番号 */
export interface TicketRow {
  label: string;
  numbers: number[];
}

/** 買い目を、ネット投票の入力欄と見比べやすい行に分ける。番号は足しも減らしもしない */
export function ticketRows({ type, form, columns }: BetTicket): TicketRow[] {
  const unit = type === "枠連" ? "枠番" : "馬番";
  const first = columns[0] ?? [];
  if (form === "ボックス" || columns.length === 1) return [{ label: unit, numbers: first }];
  const nagashi = form.endsWith("ながし");
  const isAxis = (column: number[]) => column.length === 1;
  if (ORDERED.includes(type)) {
    const role = (column: number[]) => (isAxis(column) ? "（軸）" : "（相手）");
    return columns.map((numbers, i) => ({
      label: `${i + 1}着${nagashi ? role(numbers) : ""}`,
      numbers,
    }));
  }
  if (nagashi)
    return [
      { label: "軸", numbers: columns.filter(isAxis).flat() },
      { label: "相手", numbers: columns.find((column) => !isAxis(column)) ?? [] },
    ];
  if (form === "通常") return [{ label: unit, numbers: columns.flat() }];
  return columns.map((numbers, i) => ({ label: `${i + 1}頭目`, numbers }));
}

/** 買い目を見分ける文字。買い目が変われば別の文字になり、前の印は付かない */
export const ticketKey = ({ type, form, label }: BetTicket) => `${type} ${form} ${label}`;

/** 「入力した」の印を、このブラウザに残すときの名前。予想とレースごとに分ける */
export const enteredKey = (planId: number, raceId: number) => `keiba.entered.${planId}.${raceId}`;

/** 印が付いているか。saved は ticketKey を改行で区切ったもの */
export const isEntered = (ticket: BetTicket, saved: string) => saved.split("\n").includes(ticketKey(ticket));

/** どこまで入力したか。今の買い目にあるものだけを数える */
export function progressOf(tickets: BetTicket[], saved: string) {
  const done = tickets.filter((ticket) => isEntered(ticket, saved));
  const sum = (list: BetTicket[]) => list.reduce((total, ticket) => total + ticket.points, 0);
  return { done: done.length, count: tickets.length, donePoints: sum(done), points: sum(tickets) };
}
