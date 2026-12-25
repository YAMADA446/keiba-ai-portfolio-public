import { headingsOf } from "@/lib/prompts";

/** プロンプトの本文と、見出しの一覧。Markdownは整形せず、書いたとおりに出す。
 * full は、枠の中で縦に動かさず全部を出す */
export function PromptPreview({ title, text, full }: { title: string; text: string; full?: boolean }) {
  const headings = headingsOf(text);
  return (
    <div className={full ? "preview full" : "preview"} role="region" aria-label={`${title}のプレビュー`}>
      {!full && (
        <div className="row">
          <b>{title}</b>
          <span className="sub">{text.length.toLocaleString("ja-JP")}文字</span>
        </div>
      )}
      {headings.length > 0 ? (
        <details>
          <summary>見出し（{headings.length}）</summary>
          <ul className="outline">
            {headings.map((heading, index) => (
              <li key={index} style={{ marginLeft: `${(heading.level - 1) * 1.2}em` }}>
                {heading.text}
              </li>
            ))}
          </ul>
        </details>
      ) : (
        <p className="sub">見出しがありません</p>
      )}
      <div className="pre box">{text}</div>
    </div>
  );
}
