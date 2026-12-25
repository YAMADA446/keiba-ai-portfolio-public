import type { ScriptLine, VideoScript, VideoScriptView } from "./types";

/** 並びの i 番目を、上（-1）か下（1）へ動かす。端では変えない */
export function moved<T>(items: T[], i: number, step: -1 | 1): T[] {
  const to = i + step;
  if (to < 0 || to >= items.length) return items;
  const next = [...items];
  [next[i], next[to]] = [next[to], next[i]];
  return next;
}

/** i 番目の後に、空のセリフを足す。話し手は、直前と違う人にする */
export function added(lines: ScriptLine[], i: number): ScriptLine[] {
  const speaker = lines[i]?.speaker === "ずんだもん" ? "四国めたん" : "ずんだもん";
  return [...lines.slice(0, i + 1), { speaker, text: "" }, ...lines.slice(i + 1)];
}

/** 試し見で話す1つのセリフ。scene は場面の id */
export interface SpokenLine extends ScriptLine {
  scene: string;
  heading: string;
}

/** 台本のセリフを、話す順に1列に並べる。空のセリフは飛ばす */
export const spokenLines = (scenes: VideoScriptView["scenes"], script: VideoScript): SpokenLine[] =>
  scenes.flatMap(({ id, heading }) =>
    script.scenes[id].filter((line) => line.text.trim()).map((line) => ({ ...line, scene: id, heading })),
  );
