import Link from "next/link";

import { api } from "@/lib/api";
import { PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import { talkStep } from "@/lib/prompts";
import type { PromptTalk } from "@/lib/types";

/** AIからの質問の一覧 */
function Questions({ items }: { items: string[] }) {
  return (
    <ol>
      {items.map((question, index) => (
        <li key={index}>{question}</li>
      ))}
    </ol>
  );
}

/** 指示・質問・答えのやり取りと、その結果 */
export function PromptTalkView({ talk, run, busy }: { talk: PromptTalk; run: Run; busy: boolean }) {
  const step = talkStep(talk);
  const name = PROVIDER_NAMES[talk.provider];
  return (
    <div className="talk" role="log" aria-label="やり取り">
      <p className="sub">{talk.base ? `${talk.base.label} への指示` : "前の指示"}</p>
      {talk.turns.map((turn, index) => (
        <div key={index} className={turn.who === "user" ? "said mine" : "said"}>
          <b>{turn.who === "user" ? "あなた" : `${name}の質問`}</b>
          {turn.who === "user" ? (
            <div className="pre">{turn.text}</div>
          ) : (
            <Questions items={turn.questions} />
          )}
        </div>
      ))}
      {step === "asking" && (
        <div className="said">
          <b>{name}の質問</b>
          <Questions items={talk.questions} />
        </div>
      )}
      {step === "moving" && (
        <p className="sub">
          {name}が考えています（{talk.status}）…
        </p>
      )}
      {step === "stopped" && (
        <div className="row">
          <span className="err">
            {talk.status}：{talk.error}
          </span>
          <button
            className="s"
            disabled={busy}
            onClick={() => run(() => api(`/jobs/${talk.id}/retry`, "POST"))}
          >
            同じ指示でやり直す
          </button>
        </div>
      )}
      {step === "done" && (
        <div className="said">
          <b>{name}</b>
          <div>{talk.summary}</div>
          {talk.held.length > 0 && (
            <>
              <div>反映しなかったこと：</div>
              <ul>
                {talk.held.map((text, index) => (
                  <li key={index}>{text}</li>
                ))}
              </ul>
            </>
          )}
          {talk.draft ? (
            <div>
              ✓ {talk.draft.label} の下書きができました →{" "}
              <Link href={`/prompts/${talk.draft.id}`}>変えた点を見て、使うか選ぶ</Link>
            </div>
          ) : (
            <div>直した所はありません。新しい版は作りませんでした。</div>
          )}
        </div>
      )}
    </div>
  );
}
