"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { type Run, useFetched, useStoredValue } from "@/lib/hooks";
import { READ_WELL_KEY, splitReadWell, toggleLine } from "@/lib/saved";
import type { ReadingCandidates } from "@/lib/types";

import { DataTable } from "../DataTable";
import { ErrorMessage } from "../ErrorMessage";

/** 一度に出す数。今の読みを一度に調べられる数（APIの上限）と同じ */
const PAGE = 20;

/** 台本に出てくる、まだ読み方を登録していない言葉 */
export function CandidateSection({
  version,
  run,
  busy,
  speak,
  onPick,
}: {
  /** 登録した言葉。変わったら候補を読み直す */
  version: string;
  run: Run;
  busy: boolean;
  speak: (text: string) => void;
  /** 読み方を付ける言葉を選んだ。kana は VOICEVOX の今の読み（まだ調べていなければ空） */
  onPick: (word: string, kana: string) => void;
}) {
  const { data, error } = useFetched<ReadingCandidates>("/video-readings/candidates", version);
  const [saved, setSaved] = useStoredValue(READ_WELL_KEY, (raw) => raw ?? "", "");
  const [guesses, setGuesses] = useState<Record<string, string>>({});
  const [page, setPage] = useState(0);

  const [rest, readWell] = splitReadWell(data?.words ?? [], saved);
  const pages = Math.max(1, Math.ceil(rest.length / PAGE));
  const current = Math.min(page, pages - 1); // 候補が減って、開いていたページがなくなったとき
  const shown = rest.slice(current * PAGE, (current + 1) * PAGE);
  const unknown = shown.map((c) => c.word).filter((word) => !(word in guesses));
  const guess = () =>
    run(async () => {
      const found = await api<Record<string, string>>("/video-readings/guess", "POST", { words: unknown });
      setGuesses((known) => ({ ...known, ...found }));
    });

  return (
    <section>
      <h2>読み方の候補{data && `（${rest.length}件）`}</h2>
      <p className="sub">
        新しい動画{data?.videos || ""}
        本の台本に出てくる、まだ登録していない漢字と英字の言葉です。多く出る順に並べています。読み間違いかどうかは判定していないので、「今の読み」か「聞く」で確かめてください。今の読みは言葉だけで調べるため、文の中での読みとは違うことがあります。
      </p>
      <ErrorMessage message={error} />
      {data && rest.length === 0 && (
        <p className="sub">
          {data.videos === 0 ? "台本のある動画が、まだありません。" : "確かめる言葉は、もうありません。"}
        </p>
      )}
      {shown.length > 0 && (
        <>
          <div className="row">
            <button className="s" disabled={busy || unknown.length === 0} onClick={guess}>
              今の読みを調べる
            </button>
            <span className="sub">VOICEVOX を起動しておきます。</span>
          </div>
          <DataTable headers={["言葉", "今の読み", "回数", "出てくるセリフ", "操作"]}>
            {shown.map(({ word, count, example }) => (
              <tr key={word}>
                <td>{word}</td>
                <td>{guesses[word] ?? "—"}</td>
                <td>{count}</td>
                <td className="w">{example}</td>
                <td>
                  <span className="actions">
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${word}」の出てくるセリフを聞く`}
                      onClick={() => speak(example)}
                    >
                      聞く
                    </button>
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${word}」に読み方を付ける`}
                      onClick={() => onPick(word, guesses[word] ?? "")}
                    >
                      読み方を付ける
                    </button>
                    <button
                      className="s small"
                      aria-label={`「${word}」は正しく読めている`}
                      onClick={() => setSaved(toggleLine(saved, word))}
                    >
                      正しく読めている
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </DataTable>
          {pages > 1 && (
            <div className="row">
              <button className="s" disabled={current === 0} onClick={() => setPage(current - 1)}>
                前の{PAGE}件
              </button>
              <span>
                {current + 1}／{pages}ページ
              </span>
              <button className="s" disabled={current === pages - 1} onClick={() => setPage(current + 1)}>
                次の{PAGE}件
              </button>
            </div>
          )}
        </>
      )}
      {readWell.length > 0 && (
        <details>
          <summary>正しく読めているとした言葉（{readWell.length}件。このブラウザだけに残ります）</summary>
          <div className="row">
            {readWell.map(({ word }) => (
              <button
                key={word}
                className="s small"
                aria-label={`「${word}」を候補に戻す`}
                onClick={() => setSaved(toggleLine(saved, word))}
              >
                {word}を戻す
              </button>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}
