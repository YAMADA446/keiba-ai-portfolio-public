"use client";

import Link from "next/link";
import { useCallback, useState } from "react";

import { api, messageOf } from "@/lib/api";
import { dateTime, japaneseDate } from "@/lib/format";
import { usePolling } from "@/lib/hooks";
import type { ReflectionScope, VideoReflections } from "@/lib/types";

import { ErrorMessage } from "../ErrorMessage";

const SCOPES: ReflectionScope[] = ["day", "all"];

/** 答え合わせと反省の動画を作るところ。入れる反省の範囲を選び、動画に入る内容を先に読める（ADR 0017） */
export function ReviewVideoPanel({
  planId,
  date,
  disabled,
  onCreate,
}: {
  planId: number;
  date: string;
  disabled: boolean;
  onCreate: (scope: ReflectionScope) => void;
}) {
  const [found, setFound] = useState<VideoReflections | null>(null);
  const [chosen, setChosen] = useState<ReflectionScope | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try {
      setFound(await api<VideoReflections>(`/plans/${planId}/reflections`));
      setError("");
    } catch (e) {
      setError(messageOf(e));
    }
  }, [planId]);
  usePolling(load, 15000);

  // 選んでいなければ、その日の反省。なければ全期間
  const scope = chosen ?? (found && !found.day.length && found.all.length ? "all" : "day");
  const items = found?.[scope] ?? [];
  const name = (id: ReflectionScope) => (id === "day" ? `この日（${japaneseDate(date)}）` : "全期間");
  return (
    <div>
      <h3>答え合わせと反省の動画</h3>
      <p className="sub">
        「予想と結果」に、この日の答え合わせ（◎の成績など）と、プロンプトの反省（分かったこと・直した所・見送ったこと）を加えます。人気・オッズに触れる文と、プロンプトの中身は入れません。
      </p>
      <ErrorMessage message={error} />
      <div className="row">
        <label>
          入れる反省
          <select value={scope} onChange={(e) => setChosen(e.target.value as ReflectionScope)}>
            {SCOPES.map((id) => (
              <option key={id} value={id}>
                {name(id)}
                {found && !found[id].length ? "（まだありません）" : ""}
              </option>
            ))}
          </select>
        </label>
        <button disabled={disabled || !items.length} onClick={() => onCreate(scope)}>
          答え合わせと反省の動画を作る
        </button>
      </div>
      {found && !items.length && (
        <p className="sub">
          {name(scope)}の反省がまだありません。<Link href="/review?tab=revise">「答え合わせ」の画面</Link>
          でプロンプトをAIで直すと、作れるようになります（「直す所なし」の答えでもかまいません）。
        </p>
      )}
      {items.length > 0 && (
        <details>
          <summary>動画に入る反省を読む（{items.length}）</summary>
          {items.map((item) => (
            <div key={item.job}>
              <p>
                <b>{item.target === "予想" ? "予想のプロンプト" : "荒れるレースの選び方"}</b>（
                {dateTime(item.created)}）：
                {item.edits
                  ? `直した所 ${item.edits}か所`
                  : item.version !== null
                    ? "直した所あり（数は未取得）"
                    : "直した所なし"}
                {item.version !== null && `。v${item.version}（${item.status}）`}
              </p>
              {item.summary && <p>{item.summary}</p>}
              <ul>
                {item.changes.map((text) => (
                  <li key={text}>直した理由：{text}</li>
                ))}
                {item.held.map((text) => (
                  <li key={text}>見送り：{text}</li>
                ))}
              </ul>
              {item.left_out && (
                <p className="sub">
                  動画で話せない言葉（人気・オッズ、買った金額など）を含む文は除きました。
                </p>
              )}
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
