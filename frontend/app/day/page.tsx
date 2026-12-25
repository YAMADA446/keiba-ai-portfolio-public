"use client";

import { Suspense, useCallback, useEffect, useState } from "react";

import { ConditionForm, MIN_BUDGET } from "@/components/day/ConditionForm";
import { PickSection } from "@/components/day/PickSection";
import { PlanHistory } from "@/components/day/PlanHistory";
import { isMoving, PlanSection } from "@/components/day/PlanSection";
import { SettlementSection } from "@/components/day/SettlementSection";
import { ErrorMessage } from "@/components/ErrorMessage";
import { chosenModel } from "@/components/ModelSelect";
import { Section } from "@/components/Section";
import { api, messageOf } from "@/lib/api";
import { japaneseDate, PROVIDER_NAMES, yen } from "@/lib/format";
import { latestRaceDay, useAction, usePolling, useQuery } from "@/lib/hooks";
import { DAY_FORM_KEY, initialDate, restoreForm } from "@/lib/saved";
import type {
  AiStatus,
  DayForm,
  DayPlan,
  DayPlanSummary,
  ModelListing,
  Options,
  PickPromptInfo,
  PickRecord,
} from "@/lib/types";
import { planIdOf, reviewDate } from "@/lib/url";

const INITIAL_FORM: DayForm = {
  date: "",
  budget: 10000,
  spent: 0,
  provider: "claude",
  model: "", // 空ならおすすめのモデル
  style: "大穴狙い", // 1日の予想は大穴狙いだけ。ほかの方針は選べない
  types: ["3連単"], // 選べる券種は3連単とWIN5だけ
  rescore: false,
};

export default function DayPage() {
  return (
    <Suspense>
      <DayBody />
    </Suspense>
  );
}

/** 閉じた条件の欄に出す、短いまとめ */
const summaryOf = (form: DayForm) =>
  [
    form.date && japaneseDate(form.date),
    `予算${yen(form.budget)}`,
    PROVIDER_NAMES[form.provider],
    form.types.join("・"),
  ]
    .filter(Boolean)
    .join("／");

function DayBody() {
  const { query, change: changeUrl } = useQuery();
  const planId = planIdOf(query.get("plan")); // 開いている予想はURLに残す
  const [form, setForm] = useState(INITIAL_FORM);
  const [options, setOptions] = useState<Options | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [models, setModels] = useState<ModelListing | null>(null);
  const [plans, setPlans] = useState<DayPlanSummary[]>([]);
  const [opened, setOpened] = useState<DayPlan | null>(null);
  const [loadError, setLoadError] = useState("");
  const [pickError, setPickError] = useState("");
  const [pickPrompt, setPickPrompt] = useState<PickPromptInfo | null>(null);
  const [picks, setPicks] = useState<PickRecord[]>([]);
  // 予想を切り替えた後に、前の予想の返事が届いても出さない
  const plan = opened?.id === planId ? opened : null;

  const load = useCallback(async () => {
    try {
      const [nextPlans, health] = await Promise.all([
        api<DayPlanSummary[]>("/plans"),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setPlans(nextPlans);
      setAi(health.ai);
      if (planId !== null) setOpened(await api<DayPlan>(`/plans/${planId}`));
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [planId]);
  usePolling(load, 5000);

  // 日付を変えるたびに予想まで読み直さないよう、分けて読む
  const loadPicks = useCallback(async () => {
    try {
      setPickPrompt(await api<PickPromptInfo>("/picks/prompt"));
      setPicks(form.date ? await api<PickRecord[]>(`/picks?date=${form.date}`) : []);
      setPickError("");
    } catch (e) {
      setPickError(messageOf(e));
    }
  }, [form.date]);
  usePolling(loadPicks, 5000);
  const reload = useCallback(async () => {
    await Promise.all([load(), loadPicks()]);
  }, [load, loadPicks]);
  const { run, busy, error } = useAction(reload);

  const updateForm = (next: DayForm) => {
    setForm(next);
    localStorage.setItem(DAY_FORM_KEY, JSON.stringify(next));
  };

  // 予想を開いたら、条件の欄をその予想に合わせる。前回の条件を戻し終わってから、1回だけ行う
  const [filledFrom, setFilledFrom] = useState<number | null>(null);
  if (planId === null && filledFrom !== null) setFilledFrom(null);
  if (plan && options && filledFrom !== plan.id) {
    setFilledFrom(plan.id);
    setForm({ ...INITIAL_FORM, date: plan.date, ...plan.config, model: plan.config.model ?? "" });
  }

  useEffect(() => {
    api<ModelListing>("/ai/models")
      .then(setModels)
      .catch((e) => setLoadError(messageOf(e)));
  }, []);

  useEffect(() => {
    Promise.all([api<Options>("/options"), latestRaceDay()])
      .then(([next, latest]) => {
        setOptions(next);
        // 前回の条件を戻す。方針・券種の選択肢がそろってから戻す
        const restored = restoreForm(localStorage.getItem(DAY_FORM_KEY), INITIAL_FORM);
        // 前に選べた方針（手堅くなど）・券種（単勝など）が残っていたら、今選べるものだけにする
        const known = next.styles.some((style) => style.name === restored.style);
        const types = restored.types.filter((type) => next.types.includes(type));
        setForm({
          ...restored,
          // トップの「進み具合」から開いたときは、その日（?date=）にする
          date: reviewDate(
            new URLSearchParams(window.location.search).get("date"),
            initialDate(restored.date, latest),
          ),
          // 前の入力欄では、打ち間違いで0円が残ることがあった。買えない予算は初期値に戻す
          budget: restored.budget >= MIN_BUDGET ? restored.budget : INITIAL_FORM.budget,
          style: known ? restored.style : INITIAL_FORM.style,
          types: types.length > 0 ? types : INITIAL_FORM.types,
        });
      })
      .catch((e) => setLoadError(messageOf(e)));
  }, []);

  const open = (id: number) => changeUrl("push", { plan: String(id), date: null });
  const model = chosenModel(models, form.provider, form.model);
  const sent = { ...form, model };
  const create = () =>
    run(async () => {
      const { id } = await api<{ id: number }>("/plans", "POST", sent);
      open(id);
    });
  const restart = () =>
    run(async () => {
      // 確定した予想は変えないので、新しい予想の番号が返ることがある
      const { id } = await api<{ id: number }>(`/plans/${planId}/restart`, "POST");
      open(id);
    });
  const pick = () => run(() => api("/picks", "POST", { date: form.date, provider: form.provider }));
  const change = () => run(() => api(`/plans/${planId}`, "PUT", sent));

  const incomplete = !form.date || form.types.length === 0;
  const changeable =
    plan !== null &&
    !plan.locked &&
    plan.date === form.date &&
    plan.config.provider === form.provider &&
    chosenModel(models, plan.config.provider, plan.config.model) === model;
  const opening = planId !== null; // 予想を開いているときは、買い目を先に見せる
  return (
    <>
      <h1>1日の予想</h1>
      <ErrorMessage message={error || loadError || pickError} />
      {/* key：別の予想を開いたら、開いていた欄を閉じる */}
      <Section key={`form-${planId}`} title="条件" summary={summaryOf(form)} folded={opening}>
        <ConditionForm form={form} options={options} ai={ai} models={models} onChange={updateForm} />
        <div className="row">
          <button disabled={busy || isMoving(plan) || incomplete} onClick={create}>
            この条件で予想する
          </button>
          {changeable && (
            <button className="s" disabled={busy || incomplete} onClick={change}>
              予算・方針・券種だけ変える
            </button>
          )}
        </div>
        <p className="sub">
          採点済みのレースは採点し直しません。全部採点し直すときは、予想を開いて「最初からやり直す」を押します。方針や券種を変えるだけなら、AIの枠は使いません。
        </p>
      </Section>
      <PlanHistory key={`plans-${planId}`} plans={plans} selected={planId} onOpen={open} folded={opening} />
      {opening && !plan && !loadError && <p>読み込み中…</p>}
      {plan && <PlanSection key={plan.id} plan={plan} run={run} onRestart={restart} />}
      {plan?.settlement && <SettlementSection settlement={plan.settlement} />}
      <PickSection prompt={pickPrompt} records={picks} disabled={busy || !form.date} onPick={pick} />
    </>
  );
}
