"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { SpeakerId, VideoAssets } from "@/lib/types";

import { FileButton } from "./FileButton";

const IMAGES = "image/png,image/webp,image/jpeg";
const WHO: SpeakerId[] = ["zundamon", "metan"];
export const BGM_NAMES = { normal: "ふだん", win: "的中・黒字", lose: "外れ・赤字" };
const SOURCES = { 取り込み: "画面から取り込んだもの", フォルダ: "素材フォルダに置いたもの", なし: "なし" };

const withCredit = (path: string, credit: string) =>
  credit.trim() ? `${path}?credit=${encodeURIComponent(credit.trim())}` : path;

/** 立ち絵・BGM・背景を取り込む。素材フォルダに置いたものは変えない */
export function AssetSection({ assets, run, busy }: { assets: VideoAssets; run: Run; busy: boolean }) {
  return (
    <>
      <p className="sub">
        取り込んだ素材を先に使います。外すと、素材フォルダに置いたものに戻ります（フォルダの中は変えません）。配布元の規約を読み、動画に使ってよいものだけを取り込んでください。動画を作っている間は変えられません。
      </p>
      <section>
        <h2>立ち絵</h2>
        <p className="sub">
          1枚の画像（背景が透明な
          PNG・WebP。口と目は動きません）か、差分のPNGをまとめたZIPを選びます。差分の名前は「表情_目_口.png」（表情は
          normal・happy・sad、目は open・closed、口は closed・half・open。例：normal_open_closed.png）です。
        </p>
        <div className="assets">
          {assets.characters.map((item, i) => (
            <CharacterCard key={item.name} who={WHO[i]} item={item} run={run} busy={busy} />
          ))}
        </div>
      </section>
      <section>
        <h2>BGM</h2>
        <p className="sub">
          mp3・m4a・wav・ogg が使えます。ない場面は無音になります。実在の曲の写し（JRA
          のファンファーレなど）は使わないでください。
        </p>
        <div className="assets">
          {assets.bgm.map((item) => {
            const path = `/video-assets/bgm/${item.kind}`;
            const name = BGM_NAMES[item.kind];
            return (
              <div key={item.kind}>
                <h3>{name}</h3>
                <p>今の曲：{SOURCES[item.source]}</p>
                {item.version && (
                  <audio
                    controls
                    preload="none"
                    src={`/api${path}?v=${item.version}`}
                    aria-label={`${name}の曲`}
                  />
                )}
                <FileButton
                  label={`${name}の曲を取り込む`}
                  accept="audio/*,.mp3,.m4a,.wav,.ogg"
                  disabled={busy}
                  onChoose={(file) => void run(() => api(path, "PUT", file))}
                />
                {item.source === "取り込み" && (
                  <RemoveButton name={`${name}の曲`} path={path} run={run} busy={busy} />
                )}
              </div>
            );
          })}
        </div>
        <BgmCredit key={assets.bgm_credit} assets={assets} run={run} busy={busy} />
      </section>
      <BackgroundCard item={assets.background} run={run} busy={busy} />
    </>
  );
}

function RemoveButton({ name, path, run, busy }: { name: string; path: string; run: Run; busy: boolean }) {
  return (
    <p>
      <button
        className="s"
        disabled={busy}
        onClick={() => {
          if (!confirm(`取り込んだ${name}を外します。よろしいですか？`)) return;
          void run(() => api(path, "DELETE"));
        }}
      >
        取り込んだ{name}を外す
      </button>
    </p>
  );
}

function CreditInput({ value, onChange }: { value: string; onChange: (text: string) => void }) {
  return (
    <label>
      作者の表記（説明欄に載ります。ファイルを選ぶ前に書きます）
      <input value={value} maxLength={200} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function CharacterCard({
  who,
  item,
  run,
  busy,
}: {
  who: SpeakerId;
  item: VideoAssets["characters"][number];
  run: Run;
  busy: boolean;
}) {
  const [credit, setCredit] = useState("");
  const path = `/video-assets/characters/${who}`;
  return (
    <div>
      <h3>{item.name}</h3>
      {item.version && (
        // eslint-disable-next-line @next/next/no-img-element -- 取り込んだ絵を、そのまま確かめるため
        <img className="pose" src={`/api${path}?v=${item.version}`} alt={`${item.name}の立ち絵`} />
      )}
      <p>
        今の絵：{SOURCES[item.source]}
        {item.poses > 1 && `（差分 ${item.poses}／${item.all_poses}枚）`}
        {item.poses <= 1 && item.version && "（1枚絵。口と目は動きません）"}
        <br />
        作者の表記：{item.credit || "なし"}
      </p>
      <CreditInput value={credit} onChange={setCredit} />
      <FileButton
        label={`${item.name}の立ち絵を取り込む（40MB まで）`}
        accept={`${IMAGES},.zip,application/zip`}
        disabled={busy}
        onChoose={(file) => void run(() => api(withCredit(path, credit), "PUT", file))}
      />
      {item.source === "取り込み" && (
        <RemoveButton name={`${item.name}の立ち絵`} path={path} run={run} busy={busy} />
      )}
    </div>
  );
}

function BgmCredit({ assets, run, busy }: { assets: VideoAssets; run: Run; busy: boolean }) {
  const [text, setText] = useState(assets.bgm_credit);
  return (
    <>
      <label>
        取り込んだ曲の作者の表記（1行に1つ、10行まで）
        <textarea rows={3} value={text} maxLength={3000} onChange={(e) => setText(e.target.value)} />
      </label>
      <p className="sub">
        説明欄に載る表記：{assets.bgm_credits.length > 0 ? assets.bgm_credits.join(" ／ ") : "なし"}
        （取り込んだ曲を使うときだけ、ここに書いた表記が載ります）
      </p>
      <button
        className="s"
        disabled={busy || text === assets.bgm_credit}
        onClick={() => void run(() => api("/video-assets/bgm-credit", "PUT", { text }))}
      >
        曲の表記を保存する
      </button>
    </>
  );
}

function BackgroundCard({ item, run, busy }: { item: VideoAssets["background"]; run: Run; busy: boolean }) {
  const [credit, setCredit] = useState("");
  const path = "/video-assets/background";
  return (
    <section>
      <h2>背景の画像</h2>
      <p className="sub">
        画面いっぱい（1920×1080）に広げ、はみ出す所は切り取ります。表の下には白い板を敷くので、文字は読めます。使うかどうかと板の濃さは「レイアウト」で決めます。
      </p>
      {item.version && (
        // eslint-disable-next-line @next/next/no-img-element -- 取り込んだ絵を、そのまま確かめるため
        <img src={`/api${path}?v=${item.version}`} alt="背景の画像" width={320} height={180} />
      )}
      <p>
        今の背景：{item.version ? SOURCES[item.source] : "なし（レイアウトの背景の色を使います）"}
        {item.version && (
          <>
            <br />
            作者の表記：{item.credit || "なし"}
          </>
        )}
      </p>
      <CreditInput value={credit} onChange={setCredit} />
      <FileButton
        label="背景の画像を取り込む（PNG・WebP・JPEG、20MB まで）"
        accept={IMAGES}
        disabled={busy}
        onChoose={(file) => void run(() => api(withCredit(path, credit), "PUT", file))}
      />
      {item.version && <RemoveButton name="背景の画像" path={path} run={run} busy={busy} />}
    </section>
  );
}
