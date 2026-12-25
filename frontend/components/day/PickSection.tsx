import { yen } from "@/lib/format";
import type { PickItem, PickPromptInfo, PickRecord, PickRole } from "@/lib/types";

import { DataTable } from "../DataTable";

interface Props {
  prompt: PickPromptInfo | null;
  /** 新しい順 */
  records: PickRecord[];
  disabled: boolean;
  onPick: () => void;
}

const ROLES: PickRole[] = ["本命", "挑戦"];

const mark = (item: PickItem | undefined) =>
  item ? `${item.picked ? "◯ 選んだ" : "—"}（${item.score}）` : "—";

/** 荒れるレースを、選び方の版でAIに選ばせる（ADR 0008）。挑戦の版があれば、同じ日に並べて選ぶ（ADR 0010） */
export function PickSection({ prompt, records, disabled, onPick }: Props) {
  // 役ごとに、いちばん新しい記録
  const latest = ROLES.map((role) => records.find((r) => r.role === role)).filter(
    (r): r is PickRecord => !!r,
  );
  const first = latest[0];
  const challenger = prompt?.challenger;
  return (
    <section>
      <h2>荒れるレースの選び</h2>
      <p className="sub">
        本命（今の版）：{prompt?.name ?? "なし"}
        {prompt?.problem && <span className="err">（{prompt.problem}）</span>}
        <br />
        挑戦（試す版）：
        {challenger?.name ?? "なし（プロンプトの画面で「挑戦にする」を押すと、同じ日に並べて選びます）"}
        {prompt?.challenger_problem && <span className="err">（{prompt.challenger_problem}）</span>}
      </p>
      <div className="row">
        <button disabled={disabled || !prompt?.name || !!prompt?.challenger_problem} onClick={onPick}>
          {challenger ? "この日の荒れるレースを2つの版で選ぶ" : "この日の荒れるレースを選ぶ"}
        </button>
      </div>
      <p className="sub">
        採点とオッズの取得が済んだレースだけを材料にします。AIの枠を、版の数だけ使います（追加料金にはしません）。選んだ結果で、採点と買い目は変わりません。
      </p>
      {first && (
        <>
          {latest.map((r) => (
            <p key={r.id}>
              <b>{r.role}</b>：{r.prompt_name}（{r.items.filter((x) => x.picked).length}/{r.items.length}
              レースを選んだ）{r.summary}
            </p>
          ))}
          <DataTable
            headers={[
              "レース",
              ...latest.map((r) => `${r.role}（スコア）`),
              "根拠（" + first.role + "）",
              "注目の穴馬",
              "3連単の配当",
            ]}
          >
            {first.items.map((item) => (
              <tr key={item.race_id}>
                <td>{item.key}</td>
                {latest.map((r) => (
                  <td key={r.id}>{mark(r.items.find((x) => x.race_id === item.race_id))}</td>
                ))}
                <td className="w">{item.reason}</td>
                <td className="w">{item.longshots.join("／") || "—"}</td>
                <td>{item.trifecta == null ? "結果待ち" : yen(item.trifecta)}</td>
              </tr>
            ))}
          </DataTable>
        </>
      )}
    </section>
  );
}
