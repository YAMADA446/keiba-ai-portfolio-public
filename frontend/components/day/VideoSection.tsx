"use client";

import Link from "next/link";

import { api } from "@/lib/api";
import { dateTime, minutes, PROVIDER_NAMES } from "@/lib/format";
import { type Run, useStoredValue } from "@/lib/hooks";
import { restoreVideoForm, VIDEO_FORM_KEY } from "@/lib/saved";
import type {
  AiStatus,
  DayPlan,
  ModelListing,
  ProviderId,
  ReflectionScope,
  VideoForm,
  VideoRecord,
} from "@/lib/types";

import { DataTable } from "../DataTable";
import { chosenModel, ModelNote, ModelSelect } from "../ModelSelect";
import { ReviewVideoPanel } from "./ReviewVideoPanel";

/** 指示の長さの上限（API と同じ） */
const MAX_INSTRUCTION = 500;

/** 確定した買い目を、ずんだもんと四国めたんが掛け合いで解説する動画にする。YouTube へは、利用者が押したときだけ上げる */
export function VideoSection({
  plan,
  videos,
  ai,
  models,
  disabled,
  run,
}: {
  plan: DayPlan;
  videos: VideoRecord[];
  ai: AiStatus | null;
  models: ModelListing | null;
  disabled: boolean;
  run: Run;
}) {
  // 台本を書くAI・モデル・指示。前回の条件を使う。最初は予想と同じAI、おすすめのモデル
  const [saved, setSaved] = useStoredValue<string>(VIDEO_FORM_KEY, (raw) => raw ?? "", "");
  const usable = ai && ai.providers.filter((x) => !x.paused).map((x) => x.id);
  const form = restoreVideoForm(saved || null, plan.config.provider, usable);
  const { provider, model, instruction, hold } = form;
  const change = (next: Partial<VideoForm>) => setSaved(JSON.stringify({ ...form, ...next }));
  const problem = ai?.providers.find((x) => x.id === provider)?.problem ?? "確認中";
  const working = videos.some((video) => video.state.endsWith("作っています"));
  // 結果が1つでも出ていれば、予想と結果を振り返る動画も作れる
  const settled =
    plan.settlement !== null && (plan.settlement.total.stake > 0 || plan.settlement.win5 !== null);
  const create = (results: boolean, reflection: ReflectionScope | null = null) =>
    run(() =>
      api(`/plans/${plan.id}/videos`, "POST", {
        provider,
        model: chosenModel(models, provider, model),
        instruction,
        results,
        reflection,
        hold,
      }),
    );
  return (
    <section>
      <h2>解説動画（YouTube向け）</h2>
      <p className="sub">
        確定した買い目を、ずんだもん（ボケ）と四国めたん（ツッコミ）の掛け合いで解説する動画にします（声は
        VOICEVOX）。台本はAIが書き（月額プランの枠を使い、追加料金はかかりません）、印・点数・買い目はプログラムが画面に出します。BGM
        は、結果の場面で的中なら「勝ち」、外れなら「負け」の曲に切り替えます（素材/BGM/ に置いたときだけ）。
      </p>
      {!plan.locked ? (
        <p className="sub">買い目を確定すると、動画を作れます。</p>
      ) : (
        <>
          <div className="row">
            <label>
              台本のAI
              <select
                value={provider}
                onChange={(e) => change({ provider: e.target.value as ProviderId, model: "" })}
              >
                {ai?.providers
                  .filter((x) => !x.paused)
                  .map((x) => (
                    <option key={x.id} value={x.id}>
                      {PROVIDER_NAMES[x.id]}
                      {x.problem ? "（使えません）" : ""}
                    </option>
                  ))}
              </select>
            </label>
            <ModelSelect
              listing={models}
              provider={provider}
              value={model}
              onChange={(next) => change({ model: next })}
            />
          </div>
          <ModelNote listing={models} provider={provider} value={model} />
          <label>
            動画への指示（なくてもかまいません。{MAX_INSTRUCTION}文字まで）
            <textarea
              rows={3}
              maxLength={MAX_INSTRUCTION}
              value={instruction}
              onChange={(e) => change({ instruction: e.target.value })}
              placeholder="例：全体を短めに。四国めたんのツッコミを厳しめに。本命の理由をくわしく"
            />
          </label>
          <p className="sub">
            話し方・強調する点・長さを頼めます。印・買い目・数字は変わりません。人気・オッズの話は頼めません。AI・モデル・指示は、次に開いたときもそのまま残ります。いつも使う書き方は、
            <Link href="/prompts">「プロンプト」の画面</Link>の「動画の台本」で変えられます。
          </p>
          <label className="ck">
            <input type="checkbox" checked={hold} onChange={(e) => change({ hold: e.target.checked })} />
            台本ができたら止める（試し見で確かめてから、動画を作る）
          </label>
          {problem && (
            <p className="err">
              {PROVIDER_NAMES[provider]}：{problem}
            </p>
          )}
          <div className="row">
            <button disabled={disabled || working || !!problem} onClick={() => create(false)}>
              {working ? "動画を作っています" : "予想の動画を作る"}
            </button>
            {settled && (
              <button disabled={disabled || working || !!problem} onClick={() => create(true)}>
                予想と結果の動画を作る
              </button>
            )}
          </div>
          {settled && (
            <ReviewVideoPanel
              key={plan.id}
              planId={plan.id}
              date={plan.date}
              disabled={disabled || working || !!problem}
              onCreate={(scope) => create(true, scope)}
            />
          )}
        </>
      )}
      {plan.locked && !settled && (
        <p className="sub">
          結果が出ると、着順・当たり外れ・収支を入れた「予想と結果の動画」と、プロンプトの反省も入れた「答え合わせと反省の動画」も作れます。
        </p>
      )}
      <p className="sub">
        先に VOICEVOX を起動してください（<Link href="/video">「動画」の画面</Link>
        の「VOICEVOX を起動する」）。できた動画は、下の一覧の題名を押すと、詳細の画面で YouTube
        に上げる・ダウンロード・作り直しができます（チャンネルや基本タイトルは「YouTube」の画面で決めます）。説明欄のクレジット（VOICEVOX:ずんだもん、VOICEVOX:四国めたん、立ち絵・BGM
        の作者）は消さないでください。
      </p>
      {videos.length > 0 && (
        <DataTable headers={["作った日時", "種類", "台本のAI", "状態", "題名（押すと詳細）", "長さ"]}>
          {videos.map((video) => (
            <tr key={video.id}>
              <td>{dateTime(video.created)}</td>
              <td>{video.kind}</td>
              <td>
                {PROVIDER_NAMES[video.provider]}
                <div className="sub">{video.model || "モデルの記録なし"}</div>
                {video.prompt && (
                  <div className="sub">
                    <Link href={`/prompts/${video.prompt.id}`}>台本のプロンプト {video.prompt.label}</Link>
                  </div>
                )}
              </td>
              <td>
                <b>{video.state}</b>
              </td>
              <td className="w">
                <Link href={`/video/${video.id}`}>{video.title || "（題名はまだありません）"}</Link>
              </td>
              <td>{minutes(video.duration)}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </section>
  );
}
