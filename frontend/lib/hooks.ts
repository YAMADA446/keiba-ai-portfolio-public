import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { api, apiBlob, messageOf } from "./api";
import { enteredKey } from "./tickets";
import type { ReadingDraft, SpeakerId } from "./types";
import { withQuery } from "./url";

/** 読み込みに失敗してから、読み直すまでの時間 */
const RETRY_MS = 4000;

/** 最初に1回、その後は一定の間隔で読み直す */
export function usePolling(load: () => Promise<void>, milliseconds: number) {
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), milliseconds);
    return () => clearInterval(timer);
  }, [load, milliseconds]);
}

/** 画面を開いたときと、path か version が変わったときに読む。失敗したら少し待って読み直し、読めたらエラーを消す。
 * path が null の間は読まない。読み直す間は、前のデータを残す */
export function useFetched<T>(path: string | null, version = "") {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (path === null) return;
    let current = true; // path を変えた後に届いた、前の答えは使わない
    let timer: ReturnType<typeof setTimeout> | undefined;
    api<T>(path)
      .then((next) => {
        if (!current) return;
        setData(next);
        setError("");
      })
      .catch((e) => {
        if (!current) return;
        setError(messageOf(e));
        timer = setTimeout(() => setAttempt((n) => n + 1), RETRY_MS);
      });
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [path, version, attempt]);
  return { data, error };
}

/** 選んだものをURLに残す。読み直しても、ブックマークや「戻る」でも、同じものが開く。
 * push は「戻る」で前に戻せる（予想を開くなど）。replace は履歴を増やさない（絞り込みなど）。
 * 使う画面は Suspense で包む */
export function useQuery() {
  const query = useSearchParams();
  const path = usePathname();
  const change = useCallback(
    (how: "push" | "replace", changes: Record<string, string | null>) => {
      const { pathname, search } = window.location;
      if (pathname !== path) return; // 待っている間に、ほかの画面へ移っていた
      const next = withQuery(search, changes);
      if (next === search) return;
      window.history[how === "push" ? "pushState" : "replaceState"](null, "", pathname + next);
    },
    [path],
  );
  return { query, change };
}

/** 直前の開催日（今日を含む）。分からないときは空。レースがまだないときも、読めないときも空にする */
export const latestRaceDay = () =>
  api<{ date: string | null }>("/days/latest")
    .then(({ date }) => date ?? "")
    .catch(() => "");

/** 日付の欄。選ぶまでは直前の開催日。読み込みが終わるまでは null */
export function useRaceDay(): [string | null, (date: string) => void] {
  const [latest, setLatest] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  useEffect(() => {
    void latestRaceDay().then(setLatest);
  }, []);
  return [chosen ?? latest, setChosen];
}

/** ボタンの処理をまとめる。二重に押しても1回だけ動かし、終わったら読み直す */
export function useAction(reload: () => Promise<void>) {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = useCallback(
    async (action: () => Promise<unknown>) => {
      if (running.current) return;
      running.current = true;
      setBusy(true);
      setError("");
      try {
        await action();
        await reload();
      } catch (e) {
        setError(messageOf(e));
      } finally {
        running.current = false;
        setBusy(false);
      }
    },
    [reload],
  );
  return { run, busy, error, setError };
}

export type Run = ReturnType<typeof useAction>["run"];

/** APIが作った音を聞く。次を押すと、前の音は止める */
export function useSound(run: Run) {
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => audio.current?.pause(), []); // 画面を離れたら止める
  return useCallback(
    (path: string, body: unknown) =>
      run(async () => {
        const url = URL.createObjectURL(await apiBlob(path, body));
        audio.current?.pause();
        audio.current = new Audio(url);
        audio.current.onended = () => URL.revokeObjectURL(url);
        await audio.current.play();
      }),
    [run],
  );
}

/** 動画と同じ声・読み方・話し方で読み上げる（VOICEVOX が動いているとき） */
export function useSpeech(run: Run) {
  const play = useSound(run);
  return useCallback(
    (text: string, speaker: SpeakerId, draft?: ReadingDraft) =>
      play("/video-readings/speak", { text, speaker, draft }),
    [play],
  );
}

const STORED = "keiba:stored";

function subscribeStored(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(STORED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(STORED, onChange);
  };
}

/** このブラウザに残す値。ほかの画面へ移って戻っても、前の値を使う。
 * サーバーで作るときは fallback を使い、ブラウザで開いてから保存した値に切り替える */
export function useStoredValue<T extends string>(
  key: string,
  restore: (raw: string | null) => T,
  fallback: T,
): [T, (value: T) => void] {
  const value = useSyncExternalStore(
    subscribeStored,
    () => restore(localStorage.getItem(key)),
    () => fallback,
  );
  const set = useCallback(
    (next: T) => {
      localStorage.setItem(key, next);
      window.dispatchEvent(new Event(STORED));
    },
    [key],
  );
  return [value, set];
}

const asSaved = (raw: string | null) => raw ?? "";

/** ネット投票へ入力し終えた買い目の印。このブラウザにだけ残し、APIには送らない */
export const useEntered = (planId: number, raceId: number) =>
  useStoredValue(enteredKey(planId, raceId), asSaved, "");
