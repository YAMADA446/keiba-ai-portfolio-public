"use client";

import type { ReactNode } from "react";

import { useFetched, useQuery } from "@/lib/hooks";
import { type Condition, conditionChange, conditionsOf, pointsToOneRace, searchQuery } from "@/lib/search";
import type { SearchPage } from "@/lib/types";

import { DataTable } from "../DataTable";
import { ErrorMessage } from "../ErrorMessage";
import { Pager } from "../Pager";
import { Section } from "../Section";
import { SearchForm } from "./SearchForm";

interface Props<T> {
  /** 検索するAPI */
  path: string;
  /** この画面で使う条件 */
  fields: readonly Condition[];
  headers: string[];
  /** 一覧の1行。open を押すと、そのレースを開く */
  row: (item: T, open: () => void) => ReactNode;
  idOf: (item: T) => string;
  /** 1レースの中身 */
  detail: (id: string) => ReactNode;
}

/** 検索の欄と、一覧か1レースの中身。条件と開いたレースはURLに残すので、「戻る」で一覧に戻れる。
 * 使う画面は Suspense で包む */
export function RaceSearch<T>({ path, fields, headers, row, idOf, detail }: Props<T>) {
  const { query, change } = useQuery();
  const { data, error } = useFetched<SearchPage<T>>(path + searchQuery(query, fields));
  if (!data) return error ? <ErrorMessage message={error} /> : <p>読み込み中…</p>;

  const chosen = conditionsOf(query, fields);
  const opened = query.get("open");
  // 開催日・会場・レースを選ぶと1レースに決まるので、一覧を挟まずに開く
  const shown = opened ?? (pointsToOneRace(chosen) && data.total === 1 ? idOf(data.items[0]) : null);
  const clear = Object.fromEntries([...fields, "page", "open"].map((key) => [key, null]));
  return (
    <>
      <ErrorMessage message={error} />
      <Section title="検索">
        <SearchForm
          fields={fields}
          options={data.options}
          chosen={chosen}
          onChange={(key: Condition, value) => change("replace", conditionChange(key, value))}
          onClear={() => change("replace", clear)}
        />
      </Section>
      {shown !== null ? (
        <>
          {opened && (
            <p>
              <button className="s" onClick={() => change("push", { open: null })}>
                ← 検索の一覧へ戻る
              </button>
            </p>
          )}
          {detail(shown)}
        </>
      ) : (
        <Section title={`見つかったレース（${data.total.toLocaleString("ja-JP")}件）`}>
          {data.total === 0 ? (
            <p className="sub">条件に合うレースはありません。</p>
          ) : (
            <DataTable headers={headers}>
              {data.items.map((item) => row(item, () => change("push", { open: idOf(item) })))}
            </DataTable>
          )}
          <Pager
            page={data.page}
            size={data.size}
            total={data.total}
            onPage={(page) => change("push", { page: String(page) })}
          />
        </Section>
      )}
    </>
  );
}
