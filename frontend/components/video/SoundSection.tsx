"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { type Run, useSound } from "@/lib/hooks";
import type { SoundSettings, SpeakerId, VideoAssets, VideoSound, VoiceSettings } from "@/lib/types";

import { BGM_NAMES } from "./AssetSection";

type Song = VideoAssets["bgm"][number];

const PEOPLE: [SpeakerId, string][] = [
  ["zundamon", "ずんだもん"],
  ["metan", "四国めたん"],
];

/** つまみの範囲。backend の video/sound.py と同じ */
const VOICE: {
  key: keyof VoiceSettings;
  label: string;
  min: number;
  max: number;
  step: number;
  unit: string;
}[] = [
  { key: "speed", label: "速さ", min: 70, max: 160, step: 5, unit: "%" },
  { key: "pitch", label: "声の高さ", min: -10, max: 10, step: 1, unit: "" },
  { key: "intonation", label: "抑揚", min: 0, max: 200, step: 5, unit: "%" },
  { key: "volume", label: "音量", min: 50, max: 150, step: 5, unit: "%" },
];

function Slider({
  label,
  shown,
  ...range
}: {
  label: string;
  /** 今の値。単位も付ける */
  shown: string;
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <label>
      <span>
        {label}：{shown}
      </span>
      <input type="range" {...range} onChange={(e) => range.onChange(Number(e.target.value))} />
    </label>
  );
}

/** 2人の話し方、セリフの間、BGM の大きさ。保存する前に、見本の掛け合いで聞ける */
export function SoundSection({
  sound,
  songs,
  run,
  busy,
}: {
  sound: VideoSound;
  songs: Song[];
  run: Run;
  busy: boolean;
}) {
  const [settings, setSettings] = useState(sound.settings);
  const [song, setSong] = useState<Song["kind"]>("normal");
  const play = useSound(run);
  const set = (next: Partial<SoundSettings>) => setSettings((now) => ({ ...now, ...next }));
  const changed = JSON.stringify(settings) !== JSON.stringify(sound.settings);
  const hasSong = songs.some((x) => x.kind === song && x.source !== "なし");

  const reset = () => {
    if (!confirm("声とBGMの設定を消して、標準に戻します。よろしいですか？")) return;
    void run(async () => {
      await api("/video-sound", "DELETE");
      setSettings(sound.standard);
    });
  };

  return (
    <>
      <section>
        <h2>声</h2>
        <p className="sub">
          今は{sound.saved ? "、この画面で決めた値" : "標準の値"}
          を使っています。100%（高さは 0）が VOICEVOX のふつうの声です。「聞く」の声も、保存した値になります。
        </p>
        <div className="assets">
          {PEOPLE.map(([who, name]) => (
            <fieldset key={who}>
              <legend>{name}</legend>
              {VOICE.map(({ key, label, unit, ...range }) => (
                <Slider
                  key={key}
                  {...range}
                  label={label}
                  shown={`${settings[who][key]}${unit}`}
                  value={settings[who][key]}
                  onChange={(value) => set({ [who]: { ...settings[who], [key]: value } })}
                />
              ))}
            </fieldset>
          ))}
        </div>
      </section>
      <section>
        <h2>間とBGM</h2>
        <Slider
          label="セリフの後の間"
          shown={`${(settings.gap_ms / 1000).toFixed(2)}秒`}
          min={100}
          max={1500}
          step={50}
          value={settings.gap_ms}
          onChange={(gap_ms) => set({ gap_ms })}
        />
        <Slider
          label="BGMの大きさ（声に対して）"
          shown={settings.bgm_volume ? `${settings.bgm_volume}%` : "流さない"}
          min={0}
          max={40}
          step={1}
          value={settings.bgm_volume}
          onChange={(bgm_volume) => set({ bgm_volume })}
        />
        <p className="sub">
          曲は「素材」のタブで取り込みます。流さないときは、説明欄に曲の作者を載せません。
        </p>
      </section>
      <section>
        <h2>聞いて確かめて、保存する</h2>
        <p className="sub">
          架空の短い掛け合いを、上の値で読み上げます（保存しなくても聞けます）。先に「動画」の画面で VOICEVOX
          を起動してください。
        </p>
        <div className="row">
          <label>
            重ねる曲
            <select value={song} onChange={(e) => setSong(e.target.value as Song["kind"])}>
              {songs.map(({ kind, source }) => (
                <option key={kind} value={kind}>
                  {BGM_NAMES[kind]}
                  {source === "なし" && "（曲なし）"}
                </option>
              ))}
            </select>
          </label>
          <button
            className="s"
            disabled={busy}
            onClick={() => void play("/video-sound/preview", { settings, bgm: song })}
          >
            この値で聞く
          </button>
          <button
            disabled={busy || !changed}
            onClick={() => void run(() => api("/video-sound", "PUT", settings))}
          >
            保存する
          </button>
          {sound.saved && (
            <button className="s" disabled={busy} onClick={reset}>
              標準に戻す
            </button>
          )}
        </div>
        {!hasSong && <p className="sub">この曲がないので、見本は声だけになります。</p>}
        {changed && <p className="sub">まだ保存していない変更があります。</p>}
      </section>
    </>
  );
}
