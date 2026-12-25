/** Xへ投稿する文を作る。投稿はXの画面で利用者が行う（APIは使わない。料金とキーが要るため） */

import { byRaceOrder } from "./races";
import type { PostResult, VideoPostFacts } from "./types";

export const X_MAX = 280;

/** Xは、URLを長さに関係なく23と数える */
const URL_LENGTH = 23;

/** Xの数え方。基本のラテン文字などは1、日本語や記号は2、URLは23 */
export function xLength(text: string): number {
  let total = 0;
  for (const char of text.replace(/https?:\/\/[!-~]+/g, "x".repeat(URL_LENGTH))) {
    const code = char.codePointAt(0) ?? 0;
    const light =
      code <= 4351 ||
      (code >= 8192 && code <= 8205) ||
      (code >= 8208 && code <= 8223) ||
      (code >= 8242 && code <= 8247);
    total += light ? 1 : 2;
  }
  return total;
}

interface PostRace {
  date: string;
  venue: string;
  number: number;
  name: string;
}

interface PostPrediction {
  marks: Record<string, number[]>;
  scored: { umaban: number; name: string }[];
  plan: { confidence: string; points: number; amount: number; skip: boolean; skip_reason: string };
  volatility: { level: string } | null;
}

interface Line {
  text: string;
  /** 名前を除いた短い形 */
  short?: string;
  /** 大きいほど先に削る。0は削らない */
  drop: number;
}

export function postText(race: PostRace, prediction: PostPrediction): string {
  const nameOf = (umaban: number) => prediction.scored.find((x) => x.umaban === umaban)?.name ?? "";
  const [, month, day] = race.date.split("-").map(Number);
  const named = (mark: string, drop: number): Line[] =>
    (prediction.marks[mark] ?? []).map((u) => ({
      text: `${mark}${u} ${nameOf(u)}`.trim(),
      short: `${mark}${u}`,
      drop,
    }));
  const listed = (mark: string, drop: number): Line[] => {
    const numbers = prediction.marks[mark] ?? [];
    return numbers.length ? [{ text: `${mark}${numbers.join(",")}`, drop }] : [];
  };
  const { plan, volatility } = prediction;
  const tags = ["#競馬予想", ...(/\s/.test(race.name) ? [] : [`#${race.name}`])];
  const lines: Line[] = [
    { text: `【${month}/${day} ${race.venue}${race.number}R ${race.name}】`, drop: 0 },
    ...named("◎", 0),
    ...named("○", 2),
    ...named("▲", 2),
    ...listed("△", 3),
    ...listed("☆", 5),
    ...listed("注", 5),
    { text: `自信度：${plan.confidence}${volatility ? `／波乱度：${volatility.level}` : ""}`, drop: 1 },
    {
      text: plan.skip
        ? `見送り（${plan.skip_reason}）`
        : `3連単 ${plan.points}点（${plan.amount.toLocaleString("ja-JP")}円）`,
      drop: 0,
    },
    { text: tags[0], drop: 4 },
    ...(tags[1] ? [{ text: tags[1], drop: 6 }] : []),
  ];

  const join = (items: Line[], short: boolean) =>
    items.map((line) => (short && line.short ? line.short : line.text)).join("\n");
  // 大事でない行から削り、それでも長ければ馬名を省く
  for (let level = 7; level >= 1; level--) {
    const kept = lines.filter((line) => line.drop < level);
    const text = join(kept, false);
    if (xLength(text) <= X_MAX) return text;
  }
  // 最後の手段：馬名を省き、レース名を短くする
  const rest = join(
    lines.slice(1).filter((line) => line.drop === 0),
    true,
  );
  for (let size = race.name.length; size >= 0; size--) {
    const name = size < race.name.length ? `${race.name.slice(0, size)}…` : race.name;
    const text = `【${month}/${day} ${race.venue}${race.number}R ${name}】\n${rest}`;
    if (xLength(text) <= X_MAX || size === 0) return text;
  }
  return rest;
}

const yen = (n: number) => `${n.toLocaleString("ja-JP")}円`;

const outcome = (result: PostResult | null) =>
  result === null ? "結果待ち" : result.hit ? `的中 ${yen(result.payout)}` : "不的中";

/** 動画と一緒にポストする文。予想の動画は印と点数、予想と結果の動画は当たり外れと収支を書く。
 * 後ろに動画のURLを付ける分（改行とURL）を空けて、上限に収める */
export function videoPostText(facts: VideoPostFacts): string {
  const [, month, day] = facts.date.split("-").map(Number);
  const { win5, total, results } = facts;
  const races = byRaceOrder(facts.races);
  const head = `【${month}/${day} ${facts.kind === "予想" ? "競馬予想" : facts.kind}・${facts.style}】`;
  const win5Line = win5
    ? [`WIN5 ${results ? outcome(win5.result) : `${win5.points}点（${yen(win5.amount)}）`}`]
    : [];
  const sum = total
    ? [
        `収支 ${total.profit > 0 ? "+" : ""}${yen(total.profit)}${total.roi === null ? "" : `（回収率${total.roi}%）`}`,
      ]
    : races.length + (win5 ? 1 : 0) > 1
      ? [`合計 ${yen(facts.amount)}`]
      : [];
  const build = (body: string[]) => [head, ...body, ...win5Line, ...sum, "#競馬予想", "▼解説動画"].join("\n");

  const place = (race: (typeof races)[number]) => `${race.venue}${race.number}R`;
  const numbers = (race: (typeof races)[number], mark: string) =>
    (race.marks[mark] ?? []).map(([n]) => n).join(",");
  const bet = (race: (typeof races)[number]) => `${race.types.join("・")} ${race.points}点`;

  /** 1レースだけのときの、くわしい書き方 */
  const detail = (race: (typeof races)[number]) => [
    `${place(race)} ${race.name}`,
    ...["◎", "○", "▲"].flatMap((mark) =>
      (race.marks[mark] ?? []).map(([n, name]) => `${mark}${n} ${name}`.trim()),
    ),
    ...["△", "☆", "注"].filter((mark) => numbers(race, mark)).map((mark) => `${mark}${numbers(race, mark)}`),
    `${bet(race)}（${yen(race.amount)}）${results ? ` ${outcome(race.result)}` : ""}`,
  ];
  /** 1レースを1行で書く。level が大きいほど短い */
  const row = (race: (typeof races)[number], level: number) => {
    const honmei = (race.marks["◎"] ?? []).map(([n, name]) => `◎${n}${level < 2 ? ` ${name}` : ""}`);
    const others =
      level < 1 ? ["○", "▲"].filter((m) => numbers(race, m)).map((m) => m + numbers(race, m)) : [];
    return [place(race), ...honmei, ...others, results ? outcome(race.result) : bet(race)].join(" ");
  };

  const candidates = [
    ...(races.length === 1 ? [detail(races[0])] : []),
    ...[0, 1, 2].map((level) => races.map((race) => row(race, level))),
  ];
  const limit = X_MAX - URL_LENGTH - 1;
  const fit = candidates.map(build).find((text) => xLength(text) <= limit);
  if (fit !== undefined) return fit;
  // それでも長いときは、後ろのレースを「ほかNレース」にまとめる
  for (let shown = races.length - 1; shown > 0; shown--) {
    const text = build([
      ...races.slice(0, shown).map((race) => row(race, 2)),
      `ほか${races.length - shown}レース`,
    ]);
    if (xLength(text) <= limit) return text;
  }
  return build([`${races.length}レース`]);
}

/** 文の後ろに動画のURLを付ける */
export const withUrl = (text: string, url: string) => `${text.trimEnd()}\n${url}`;

export function postIntentUrl(text: string): string {
  return `https://x.com/intent/post?text=${encodeURIComponent(text)}`;
}
