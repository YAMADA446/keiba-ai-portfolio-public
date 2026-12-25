"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiBlob, messageOf } from "@/lib/api";
import type { SpokenLine } from "@/lib/script";

import { ErrorMessage } from "../ErrorMessage";

/** 動画を作る前の試し見（ADR 0024）。動画と同じ絵と声を、1つのセリフずつ出す。保存していない台本も見られる */
export function ScenePreview({
  videoId,
  lines,
  start,
  gap,
  onClose,
}: {
  videoId: number;
  lines: SpokenLine[];
  /** 始めに出すセリフ */
  start: number;
  /** セリフの後の間（ミリ秒） */
  gap: number;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const made = useRef(new Map<string, Promise<string>>()); // 作った絵と声のURL。戻ったときに作り直さない
  const [at, setAt] = useState(start);
  const [playing, setPlaying] = useState(false);
  const [shown, setShown] = useState({ at: -1, url: "" });
  const [error, setError] = useState("");
  const line = lines[at];

  const make = useCallback(
    (kind: "絵" | "声", i: number): Promise<string> => {
      const key = `${kind}${i}`;
      const before = made.current.get(key);
      if (before) return before;
      const { scene, speaker, text } = lines[i];
      const blob =
        kind === "絵"
          ? apiBlob(`/videos/${videoId}/frame`, { scene, speaker, text })
          : apiBlob("/video-readings/speak", {
              text,
              speaker: speaker === "ずんだもん" ? "zundamon" : "metan",
            });
      const url = blob.then((x) => URL.createObjectURL(x));
      made.current.set(key, url);
      url.catch(() => made.current.delete(key)); // 失敗したものは、次に作り直す
      return url;
    },
    [lines, videoId],
  );

  useEffect(() => {
    dialog.current?.showModal();
    const urls = made.current;
    return () => {
      for (const url of urls.values()) void url.then(URL.revokeObjectURL, () => {});
      urls.clear();
    };
  }, []);

  useEffect(() => {
    let current = true;
    make("絵", at)
      .then((url) => {
        if (current) setShown({ at, url });
      })
      .catch((e) => {
        if (current) setError(messageOf(e));
      });
    return () => {
      current = false;
    };
  }, [at, make]);

  useEffect(() => {
    const player = audio.current;
    if (!playing || !player) return;
    let current = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const last = at === lines.length - 1;
    player.onended = () => {
      timer = setTimeout(() => (last ? setPlaying(false) : setAt(at + 1)), gap);
    };
    Promise.all([make("声", at), make("絵", at)])
      .then(([url]) => {
        if (!current) return;
        player.src = url;
        return player.play();
      })
      .catch((e) => {
        if (!current) return;
        setPlaying(false);
        setError(messageOf(e));
      });
    if (!last) for (const kind of ["声", "絵"] as const) make(kind, at + 1).catch(() => {}); // 次を先に作っておく
    return () => {
      current = false;
      clearTimeout(timer);
      player.pause();
    };
  }, [at, playing, gap, lines, make]);

  const go = (next: number) => {
    setError("");
    setAt(next);
  };

  return (
    <dialog ref={dialog} className="scene-preview" aria-label="試し見" onClose={onClose}>
      <h2>{line.heading}</h2>
      <div className="screen">
        {shown.url && (
          // eslint-disable-next-line @next/next/no-img-element -- その場で描いた絵のため
          <img src={shown.url} alt={`${lines[shown.at].speaker}：${lines[shown.at].text}`} />
        )}
        {shown.at !== at && !error && <p className="sub">描いています…</p>}
      </div>
      <ErrorMessage message={error} />
      {/* セリフは、絵の中の字幕と alt にも出している */}
      <audio ref={audio} />
      <div className="row">
        <button
          onClick={() => {
            setError("");
            setPlaying(!playing);
          }}
        >
          {playing ? "止める" : "声つきで再生"}
        </button>
        <button className="s" disabled={at === 0} onClick={() => go(at - 1)}>
          前のセリフ
        </button>
        <button className="s" disabled={at === lines.length - 1} onClick={() => go(at + 1)}>
          次のセリフ
        </button>
        <span>
          {at + 1}／{lines.length}
        </span>
        <button className="s" onClick={() => dialog.current?.close()}>
          閉じる
        </button>
      </div>
      <p className="sub">
        今の動画の設定で描いています。口の動き・まばたき・BGM は入りません。声には VOICEVOX の起動が要ります。
      </p>
    </dialog>
  );
}
