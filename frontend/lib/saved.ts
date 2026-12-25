import type { DayForm, JobStatus, PromptKind, ProviderId, VideoForm } from "./types";

/** 1日の予想の条件を、このブラウザに残すときの名前 */
export const DAY_FORM_KEY = "keiba.dayForm";

const sameKind = (value: unknown, base: unknown) =>
  Array.isArray(base)
    ? Array.isArray(value) && value.every((x) => typeof x === "string")
    : typeof value === typeof base && !Array.isArray(value) && value !== null;

/** 保存してある条件を戻す。壊れた値や型の合わない値は使わず、初期値のままにする */
export function restoreForm<T extends DayForm | VideoForm>(raw: string | null, initial: T): T {
  let saved: unknown;
  try {
    saved = raw === null ? null : JSON.parse(raw);
  } catch {
    return initial;
  }
  if (typeof saved !== "object" || saved === null || Array.isArray(saved)) return initial;
  const record = saved as Record<string, unknown>;
  const form: Record<string, unknown> = { ...initial };
  for (const key of Object.keys(initial)) {
    if (sameKind(record[key], form[key])) form[key] = record[key];
  }
  return form as unknown as T;
}

/** 日付の初期値。直前の開催日にする。これからの日を選んであったときだけ、それを残す */
export const initialDate = (saved: string, latest: string) => (saved > latest ? saved : latest);

/** 動画を作る条件を、このブラウザに残すときの名前 */
export const VIDEO_FORM_KEY = "keiba.videoForm";

/** 前回の動画の条件を戻す。残したAIが今は選べないなら、予想と同じAI（おすすめのモデル）にする。
 * usable は今選べるAI。まだ分からなければ null */
export function restoreVideoForm(
  raw: string | null,
  planProvider: ProviderId,
  usable: ProviderId[] | null,
): VideoForm {
  const form = restoreForm<VideoForm>(raw, {
    provider: planProvider,
    model: "",
    instruction: "",
    hold: false,
  });
  if (usable && !usable.includes(form.provider)) return { ...form, provider: planProvider, model: "" };
  return form;
}

/** 処理の状況で、最後に選んだ絞り込みを、このブラウザに残すときの名前 */
export const JOB_STATUS_KEY = "keiba.jobStatus";

const JOB_STATUSES: readonly JobStatus[] = ["待ち", "処理中", "完了", "失敗", "枠切れ"];

/** 保存してある絞り込みを戻す。ない・知らない値のときは「すべて」（空） */
export function restoreJobStatus(raw: string | null): JobStatus | "" {
  return JOB_STATUSES.find((status) => status === raw) ?? "";
}

/** プロンプトの画面で、最後に開いたタブを、このブラウザに残すときの名前 */
export const PROMPT_TAB_KEY = "keiba.promptTab";

/** 保存してあるタブを戻す。ない・知らない値のときは「予想」 */
export function restorePromptTab(raw: string | null): PromptKind {
  return raw === "レース選び" || raw === "動画" ? raw : "予想";
}

/** 読み方の候補のうち「正しく読めている」とした言葉を、このブラウザに残すときの名前。改行で区切る */
export const READ_WELL_KEY = "keiba.readWell";

/** 候補を、まだ確かめていないものと、「正しく読めている」としたものに分ける */
export function splitReadWell<T extends { word: string }>(candidates: T[], saved: string): [T[], T[]] {
  const words = new Set(saved.split("\n"));
  return [candidates.filter((c) => !words.has(c.word)), candidates.filter((c) => words.has(c.word))];
}

/** 改行で区切った言葉を、なければ足し、あれば外す */
export function toggleLine(saved: string, word: string): string {
  const words = saved.split("\n").filter(Boolean);
  return (words.includes(word) ? words.filter((w) => w !== word) : [...words, word]).join("\n");
}
