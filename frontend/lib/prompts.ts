import { api } from "./api";
import type { PickPromptInfo, PickRole, PromptInfo, PromptKind, PromptTalk, PromptTalks } from "./types";

/** 画面に出す、種類の名前 */
export const PROMPT_KIND_NAMES: Record<PromptKind, string> = {
  予想: "予想のプロンプト",
  レース選び: "荒れるレースの選び方",
  動画: "動画の台本",
};

export interface PromptLists {
  /** 予想のプロンプトの版 */
  scoring: PromptInfo[];
  /** 荒れるレースの選び方の版 */
  picking: PromptInfo[];
  /** 解説動画の台本のプロンプトの版 */
  video: PromptInfo[];
  /** レース選びの、今の版（本命）と試す版（挑戦）。ファイルの版のこともある */
  current: PickPromptInfo;
  /** 指示で直す、最後のやり取り */
  talks: PromptTalks;
}

/** 種類ごとの版の一覧と、レース選びで今使っている版を読む */
export async function loadPromptLists(): Promise<PromptLists> {
  const [scoring, picking, video, current, talks] = await Promise.all([
    api<PromptInfo[]>("/prompts"),
    api<PromptInfo[]>(`/prompts?kind=${encodeURIComponent("レース選び")}`),
    api<PromptInfo[]>(`/prompts?kind=${encodeURIComponent("動画")}`),
    api<PickPromptInfo>("/picks/prompt"),
    api<PromptTalks>("/prompt-edits"),
  ]);
  return { scoring, picking, video, current, talks };
}

/** 版を画面の場所に使う名前。番号のない標準のファイルは default */
export const promptKey = (prompt: PromptInfo) => String(prompt.id ?? "default");

/** 詳細の画面の場所 */
export const promptPath = (prompt: PromptInfo) => `/prompts/${promptKey(prompt)}`;

/** Markdownの本文を読むAPIの場所 */
export const promptFile = (prompt: PromptInfo) => `/prompts/${promptKey(prompt)}.md`;

/** 版の番号。v7 か v7.1。標準のファイルは「—」 */
export function versionLabel({ version, minor }: PromptInfo): string {
  if (version === null) return "—";
  return minor ? `v${version}.${minor}` : `v${version}`;
}

/** やり取りの段階。new は、まだ指示がないとき */
export function talkStep(talk: PromptTalk | null): "new" | "moving" | "stopped" | "asking" | "done" {
  if (!talk) return "new";
  if (talk.status === "待ち" || talk.status === "処理中") return "moving";
  if (talk.status !== "完了") return "stopped";
  return talk.questions.length > 0 ? "asking" : "done";
}

/** 元にした版の番号。分からなければ「—」 */
export function parentVersion(prompts: PromptInfo[], prompt: PromptInfo): string {
  const parent = prompts.find((other) => other.id !== null && other.id === prompt.parent_id);
  return parent ? versionLabel(parent) : "—";
}

/** レース選びの版の役割。DBの版は id で見分ける（昇格した版と元の版は中身が同じ）。
 * ファイルの版は、中身が同じなら、その役割とみなす */
export function pickRoleOf(prompt: PromptInfo, current: PickPromptInfo | null): PickRole | null {
  const same = (chosen: { id: number | null; hash: string | null } | null | undefined) =>
    !!chosen && (chosen.id === null ? chosen.hash === prompt.hash : chosen.id === prompt.id);
  if (same(current)) return "本命";
  return same(current?.challenger) ? "挑戦" : null;
}

/** 版の状態（使用中・本命・挑戦・下書き） */
export function stateOf(prompt: PromptInfo, current: PickPromptInfo | null): string {
  const using = prompt.kind === "レース選び" ? pickRoleOf(prompt, current) : prompt.active && "使用中";
  if (using) return `✓ ${using}`;
  return prompt.note ? "下書き（未使用）" : "";
}

/** 新しい版から順に並べる。版のない標準のファイルは最後。元の配列は変えない */
export function newestFirst(prompts: PromptInfo[]): PromptInfo[] {
  return [...prompts].sort((a, b) => (b.version ?? 0) - (a.version ?? 0) || b.minor - a.minor);
}

export interface Heading {
  level: number;
  text: string;
}

/** Markdownの見出し（# 〜 ######）を順に取り出す。コードの囲み（```）の中は見ない */
export function headingsOf(text: string): Heading[] {
  const headings: Heading[] = [];
  let inCode = false;
  for (const line of text.split("\n")) {
    if (/^ {0,3}(```|~~~)/.test(line)) {
      inCode = !inCode;
      continue;
    }
    const match = inCode ? null : /^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$/.exec(line);
    if (match) headings.push({ level: match[1].length, text: match[2] });
  }
  return headings;
}
