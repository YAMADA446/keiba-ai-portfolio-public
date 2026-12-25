"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api";

/** 架空データのデモだと、どの画面でも分かるようにする */
export function DemoBanner() {
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    api<{ demo: boolean }>("/health")
      .then((health) => setDemo(health.demo))
      .catch(() => setDemo(false));
  }, []);
  if (!demo) return null;
  return <p className="demo">デモ：馬、成績、予想、結果はすべて架空です。実際の成績ではありません。</p>;
}
