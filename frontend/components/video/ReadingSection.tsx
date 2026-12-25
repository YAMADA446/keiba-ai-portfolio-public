"use client";

import { useRef, useState } from "react";

import { api } from "@/lib/api";
import { type Run, useSpeech } from "@/lib/hooks";
import { accentOptions, accentText } from "@/lib/accent";
import type { ReadingDraft, SpeakerId, VideoReading, VoicevoxStatus } from "@/lib/types";

import { DataTable } from "../DataTable";
import { CandidateSection } from "./CandidateSection";
import { VoicevoxPanel } from "./VoicevoxPanel";

/** 言葉の読み方。声だけに使い、字幕は変えない */
export function ReadingSection({
  readings,
  voice,
  run,
  busy,
}: {
  readings: VideoReading[];
  voice: VoicevoxStatus | null;
  run: Run;
  busy: boolean;
}) {
  const [word, setWord] = useState("");
  const [kana, setKana] = useState("");
  const [accent, setAccent] = useState<number | null>(0);
  const kanaInput = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState<number | null>(null); // 直している読み方の番号
  const [sample, setSample] = useState("");
  const [speaker, setSpeaker] = useState<SpeakerId>("zundamon");

  const clear = () => {
    setWord("");
    setKana("");
    setAccent(0);
    setEditing(null);
  };
  /** 上の欄まで画面を動かす。固定のメニューの裏に隠れないよう、まん中に出す */
  const showForm = () => {
    kanaInput.current?.focus({ preventScroll: true });
    kanaInput.current?.scrollIntoView({ block: "center" });
  };
  const options = accentOptions(kana);
  // 読み方を短くして、選んだ所がなくなったら「下がらない」に戻す
  const chosen = options.some((o) => o.accent === accent) ? accent : 0;
  const draft: ReadingDraft = { word, reading: kana, accent: chosen };
  const save = () =>
    run(async () => {
      if (editing === null) await api("/video-readings", "POST", draft);
      else await api(`/video-readings/${editing}`, "PUT", draft);
      clear();
    });
  const say = useSpeech(run);
  const speak = (text: string) => say(text, speaker);

  return (
    <>
      <section>
        <h2>{editing === null ? "読み上げ辞書に足す" : "読み上げ辞書を直す"}</h2>
        <p className="sub">
          声が読み間違える言葉を登録します（地名・レース名・馬名など）。変わるのは声だけで、字幕はそのままです。数字だけの言葉は、画面の数字と食い違うので登録できません。アクセントは、声が下がる所を「↘」で選びます。登録した内容は、読み上げるときに
          VOICEVOX の辞書へ写すので、VOICEVOX が止まっていても登録と編集ができます。
        </p>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <label>
            言葉
            <input value={word} maxLength={40} onChange={(e) => setWord(e.target.value)} />
          </label>
          <label>
            読み方（ひらがなかカタカナ）
            <input ref={kanaInput} value={kana} maxLength={60} onChange={(e) => setKana(e.target.value)} />
          </label>
          <label>
            アクセント
            <select
              value={chosen ?? ""}
              onChange={(e) => setAccent(e.target.value === "" ? null : Number(e.target.value))}
            >
              {options.map((o) => (
                <option key={o.accent ?? "auto"} value={o.accent ?? ""}>
                  {o.text}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="s"
            disabled={busy || !word.trim() || !kana.trim()}
            onClick={() => say(`${word.trim()}が勝つのだ`, speaker, draft)}
          >
            登録する前に聞く
          </button>
          <button disabled={busy || !word.trim() || !kana.trim()}>
            {editing === null ? "登録する" : "直した内容で保存する"}
          </button>
          {editing !== null && (
            <button type="button" className="s" onClick={clear}>
              やめる
            </button>
          )}
        </form>
      </section>
      <section>
        <h2>聞いて確かめる</h2>
        <p className="sub">
          登録した読み方とアクセントで読み上げます。聞くときだけ、VOICEVOX を起動しておきます。
        </p>
        {voice && <VoicevoxPanel status={voice} run={run} busy={busy} />}
        <div className="row">
          <label>
            声
            <select value={speaker} onChange={(e) => setSpeaker(e.target.value as SpeakerId)}>
              <option value="zundamon">ずんだもん</option>
              <option value="metan">四国めたん</option>
            </select>
          </label>
          <label>
            読み上げる文（80文字まで）
            <input
              value={sample}
              maxLength={80}
              size={40}
              placeholder="例：中山11Rの本命なのだ"
              onChange={(e) => setSample(e.target.value)}
            />
          </label>
          <button className="s" disabled={busy || !sample.trim()} onClick={() => speak(sample)}>
            聞く
          </button>
        </div>
      </section>
      <CandidateSection
        version={readings.map((r) => r.word).join("\n")}
        run={run}
        busy={busy}
        speak={speak}
        onPick={(nextWord, nextKana) => {
          setEditing(null);
          setWord(nextWord);
          setKana(nextKana);
          setAccent(0);
          showForm();
        }}
      />
      <section>
        <h2>読み上げ辞書（{readings.length}件）</h2>
        {readings.length === 0 ? (
          <p className="sub">まだありません。</p>
        ) : (
          <DataTable headers={["言葉", "読み方", "アクセント", "操作"]}>
            {readings.map((item) => (
              <tr key={item.id}>
                <td className="w">{item.word}</td>
                <td className="w">{item.reading}</td>
                <td className="w">{accentText(item.reading, item.accent)}</td>
                <td>
                  <span className="actions">
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${item.word}」を聞く`}
                      onClick={() => speak(item.word)}
                    >
                      聞く
                    </button>
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${item.word}」を直す`}
                      onClick={() => {
                        setEditing(item.id);
                        setWord(item.word);
                        setKana(item.reading);
                        setAccent(item.accent);
                        showForm();
                      }}
                    >
                      直す
                    </button>
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${item.word}」を消す`}
                      onClick={() => {
                        if (!confirm(`「${item.word}」の読み方を消します。よろしいですか？`)) return;
                        void run(async () => {
                          await api(`/video-readings/${item.id}`, "DELETE");
                          if (editing === item.id) clear();
                        });
                      }}
                    >
                      消す
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </DataTable>
        )}
      </section>
    </>
  );
}
