"use client";

import { useEffect, useState } from "react";

import { api, apiBlob, messageOf } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { VideoLayout, VideoLayoutSettings } from "@/lib/types";

import { ErrorMessage } from "../ErrorMessage";

type KeyOf<T> = {
  [K in keyof VideoLayoutSettings]: VideoLayoutSettings[K] extends T ? K : never;
}[keyof VideoLayoutSettings];

/** 数字の欄。範囲は backend の video/layout.py と同じ */
const NUMBERS: { key: KeyOf<number>; label: string; min: number; max: number; step: number; unit: string }[] =
  [
    { key: "character_scale", label: "立ち絵の大きさ", min: 50, max: 100, step: 5, unit: "%" },
    { key: "table_width", label: "表の幅", min: 600, max: 1000, step: 10, unit: "px" },
    {
      key: "table_size",
      label: "表の文字（入りきらないときは小さくなります）",
      min: 34,
      max: 64,
      step: 2,
      unit: "px",
    },
    {
      key: "subtitle_size",
      label: "字幕の文字（長いときは小さくなります）",
      min: 40,
      max: 72,
      step: 2,
      unit: "px",
    },
  ];
const COLORS: [key: "header_color" | "background_color" | "zundamon_color" | "metan_color", label: string][] =
  [
    ["header_color", "見出しの帯"],
    ["background_color", "背景"],
    ["zundamon_color", "ずんだもんの字幕"],
    ["metan_color", "四国めたんの字幕"],
  ];
const WAIT_MS = 400; // つまみを動かしている間は、見本を頼まない

/** レイアウトの見本。動画と同じプログラムが、今の素材で描く */
function useLook(settings: VideoLayoutSettings, version: string) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const body = JSON.stringify(settings);
  useEffect(() => {
    const stop = new AbortController();
    const timer = setTimeout(() => {
      apiBlob("/video-layouts/preview", JSON.parse(body), stop.signal)
        .then((image) => {
          if (stop.signal.aborted) return;
          setUrl(URL.createObjectURL(image));
          setError("");
        })
        .catch((e) => {
          if (!stop.signal.aborted) setError(messageOf(e));
        });
    }, WAIT_MS);
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [body, version]);
  useEffect(() => () => URL.revokeObjectURL(url), [url]); // 見本が替わったら、前の絵を捨てる
  return { url, error };
}

interface Props {
  layout: VideoLayout;
  names: string[];
  /** 素材が変わると変わる印。見本を描き直す */
  look: string;
  run: Run;
  busy: boolean;
  onSaved: (id: number) => void;
}

export function LayoutForm({ layout, names, look, run, busy, onSaved }: Props) {
  const [settings, setSettings] = useState(layout.settings);
  const [name, setName] = useState(layout.id === null ? "" : layout.name);
  const { url, error } = useLook(settings, look);
  const set = (next: Partial<VideoLayoutSettings>) => setSettings((now) => ({ ...now, ...next }));
  const changed = JSON.stringify(settings) !== JSON.stringify(layout.settings) || name !== layout.name;

  const create = () =>
    run(async () => {
      const { id } = await api<{ id: number }>("/video-layouts", "POST", { name, settings });
      onSaved(id);
    });
  const update = () => run(() => api(`/video-layouts/${layout.id}`, "PUT", { name, settings }));

  return (
    <section>
      <h2>「{layout.name}」の中身</h2>
      <p className="sub">
        {layout.id === null
          ? "「標準」は変えられません。下で変えて、名前を付けると、新しいレイアウトとして残せます。"
          : "使用中のレイアウトを直すと、次に作る動画から変わります。"}
        表・立ち絵・字幕が重ならない範囲だけを選べます。クレジットは、いつも右上に出ます。
      </p>
      <div className="layout-form">
        <div>
          <label>
            左に立つ人（もう1人は右）
            <select
              value={settings.left}
              onChange={(e) => set({ left: e.target.value as VideoLayoutSettings["left"] })}
            >
              <option>四国めたん</option>
              <option>ずんだもん</option>
            </select>
          </label>
          <label className="ck">
            <input
              type="checkbox"
              checked={settings.characters}
              onChange={(e) => set({ characters: e.target.checked })}
            />
            立ち絵を出す
          </label>
          {NUMBERS.map(({ key, label, min, max, step, unit }) => (
            <label key={key}>
              <span>
                {label}：{settings[key]}
                {unit}
              </span>
              <input
                type="range"
                min={min}
                max={max}
                step={step}
                value={settings[key]}
                onChange={(e) => set({ [key]: Number(e.target.value) })}
              />
            </label>
          ))}
          <div className="row">
            {COLORS.map(([key, label]) => (
              <label key={key}>
                {label}
                <input type="color" value={settings[key]} onChange={(e) => set({ [key]: e.target.value })} />
              </label>
            ))}
          </div>
          <label className="ck">
            <input
              type="checkbox"
              checked={settings.use_background}
              onChange={(e) => set({ use_background: e.target.checked })}
            />
            取り込んだ背景の画像を使う（なければ背景の色）
          </label>
          <label>
            <span>表の下の白い板の濃さ（背景の画像を使うとき）：{settings.panel}%</span>
            <input
              type="range"
              min={70}
              max={100}
              step={5}
              value={settings.panel}
              onChange={(e) => set({ panel: Number(e.target.value) })}
            />
          </label>
        </div>
        <div className="look">
          <h3>見本（架空のレース）</h3>
          <ErrorMessage message={error} />
          {url ? (
            // eslint-disable-next-line @next/next/no-img-element -- その場で描いた見本のため
            <img src={url} alt="レイアウトの見本" width={960} height={540} />
          ) : (
            !error && <p className="sub">描いています…</p>
          )}
        </div>
      </div>
      <div className="row">
        <label>
          名前（30文字まで）
          <input value={name} maxLength={30} onChange={(e) => setName(e.target.value)} />
        </label>
        {layout.id !== null && (
          <button disabled={busy || !changed || !name.trim() || !!error} onClick={() => void update()}>
            上書きして保存する
          </button>
        )}
        <button
          className={layout.id === null ? undefined : "s"}
          disabled={busy || !name.trim() || names.includes(name.trim()) || !!error}
          onClick={() => void create()}
        >
          新しいレイアウトとして残す
        </button>
      </div>
      <p className="sub">残しただけでは使いません。一覧の「使う」を押すと、次の動画から使います。</p>
    </section>
  );
}
