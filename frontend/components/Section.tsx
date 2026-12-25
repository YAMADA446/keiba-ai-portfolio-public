import type { ReactNode } from "react";

interface Props {
  title: string;
  /** 折りたたんだときに、見出しの横に出す短い説明 */
  summary?: string;
  /** 最初は閉じておく。よく見るものを上に出すため */
  folded?: boolean;
  children: ReactNode;
}

/** 見出しつきの枠。folded なら、見出しを押すと開く */
export function Section({ title, summary, folded = false, children }: Props) {
  if (!folded)
    return (
      <section>
        <h2>{title}</h2>
        {children}
      </section>
    );
  return (
    <section className="fold">
      <details>
        <summary>
          <h2>{title}</h2>
          {summary && <span className="sub">{summary}</span>}
        </summary>
        {children}
      </details>
    </section>
  );
}
