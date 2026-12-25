"use client";

import { pageCount } from "@/lib/format";

interface PagerProps {
  page: number;
  size: number;
  total: number;
  onPage: (page: number) => void;
}

/** 前後のページへ動くボタンと、いまの位置 */
export function Pager({ page, size, total, onPage }: PagerProps) {
  const pages = pageCount(total, size);
  if (pages <= 1) return null;
  const from = (page - 1) * size + 1;
  const to = Math.min(page * size, total);
  return (
    <nav className="row pager" aria-label="ページ">
      <button className="s" disabled={page <= 1} onClick={() => onPage(1)}>
        « 最初
      </button>
      <button className="s" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        ‹ 前へ
      </button>
      <span aria-live="polite">
        {page} / {pages}ページ（{from}〜{to}件目／全{total}件）
      </span>
      <button className="s" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        次へ ›
      </button>
      <button className="s" disabled={page >= pages} onClick={() => onPage(pages)}>
        最後 »
      </button>
    </nav>
  );
}
