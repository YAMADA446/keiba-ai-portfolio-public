import { describe, expect, test } from "vitest";

import { accentOptions, accentText, moras } from "./accent";
import {
  chanceText,
  combination,
  dateTime,
  goingText,
  japaneseDate,
  minutes,
  numbersIn,
  oddsText,
  pageCount,
  parsePopularity,
  parseYen,
  payoutRange,
  percent,
  signedYen,
  tokens,
  tokenUsage,
} from "./format";
import { byRaceOrder, extraBudget, groupBySkipReason, groupRaces, splitBySkip } from "./races";
import { planLabel, splitPlans } from "./plans";
import { postIntentUrl, postText, videoPostText, withUrl, X_MAX, xLength } from "./post";
import { headingsOf, newestFirst, pickRoleOf, promptPath, stateOf, talkStep, versionLabel } from "./prompts";
import {
  initialDate,
  restoreForm,
  restoreJobStatus,
  restorePromptTab,
  restoreVideoForm,
  splitReadWell,
  toggleLine,
} from "./saved";
import { type StreamEvent, sseParser } from "./sse";
import type {
  BetTicket,
  DayPlanSummary,
  PickPromptInfo,
  PromptInfo,
  PromptTalk,
  RaceSummary,
  VideoPostFacts,
} from "./types";
import {
  CARD_CONDITIONS,
  conditionChange,
  conditionsOf,
  pointsToOneRace,
  RESULT_CONDITIONS,
  searchQuery,
  withChosen,
} from "./search";
import { added, moved, spokenLines } from "./script";
import { enteredKey, progressOf, ticketKey, ticketRows } from "./tickets";
import { isCurrent, planIdOf, reviewDate, reviewTab, videoTab, withQuery } from "./url";
import { labelIndexes, yenTicks } from "./chart";

describe("読み方のアクセント", () => {
  test("拍の数え方は、APIと同じ", () => {
    expect(moras("きゃっと")).toEqual(["キャ", "ッ", "ト"]);
    expect(moras("ファッション")).toEqual(["ファ", "ッ", "ショ", "ン"]);
    expect(moras("カァ")).toEqual(["カ", "ァ"]);
  });
  test("下がる所を選べる", () => {
    expect(accentOptions("かくう").map((o) => [o.accent, o.text])).toEqual([
      [0, "カクウ（下がらない）"],
      [1, "カ↘クウ"],
      [2, "カク↘ウ"],
      [3, "カクウ↘（次の言葉で下がる）"],
      [null, "VOICEVOX に任せる"],
    ]);
    expect(accentOptions("").map((o) => o.text)).toEqual(["下がらない", "VOICEVOX に任せる"]);
    expect(accentText("カクウ", null)).toBe("VOICEVOX に任せる");
  });
});

describe("SSE", () => {
  test("途中で切れても、つなぎ直す", () => {
    const events: StreamEvent[] = [];
    const feed = sseParser((event) => events.push(event));
    feed('data: {"te');
    feed('xt":"あ"}\n\n: wait\n\ndata: {"done":true}\n');
    feed("\n");
    expect(events).toEqual([{ text: "あ" }, { done: true }]);
  });
});

describe("人気の読み取り", () => {
  test("人気順の並び", () => expect(parsePopularity("3, 1, 5")).toEqual({ 3: 1, 1: 2, 5: 3 }));
  test("馬番と人気の行", () => expect(parsePopularity("1 4\n2 1\n")).toEqual({ 1: 4, 2: 1 }));
  test("空なら空", () => expect(parsePopularity(" ")).toEqual({}));
});

describe("金額の読み取り", () => {
  test("半角・全角・カンマ・円を読む", () => {
    expect(parseYen("5000")).toBe(5000);
    expect(parseYen("５０００")).toBe(5000);
    expect(parseYen(" 12,300円 ")).toBe(12300);
    expect(parseYen("１２，３００")).toBe(12300);
    expect(parseYen("0")).toBe(0);
  });
  test("空や、金額でない文字は読まない", () => {
    for (const text of ["", " ", "円", "abc", "-100", "1.5", "１２a"]) expect(parseYen(text)).toBeNull();
  });
});

describe("日付の初期値", () => {
  test("直前の開催日にする。これからの日を選んであれば残す", () => {
    expect(initialDate("", "2026-12-13")).toBe("2026-12-13");
    expect(initialDate("2026-12-06", "2026-12-13")).toBe("2026-12-13");
    expect(initialDate("2026-12-19", "2026-12-13")).toBe("2026-12-19");
    expect(initialDate("2026-12-06", "")).toBe("2026-12-06"); // 開催日が分からない
  });
});

describe("表示", () => {
  test("馬番を取り出す", () => expect(numbersIn("15-16-2")).toEqual([15, 16, 2]));
  test("着順を当てる券種だけ矢印", () => {
    expect(combination("馬単", [1, 2])).toBe("1→2");
    expect(combination("馬連", [1, 2])).toBe("1-2");
  });
  test("収支と割合", () => {
    expect(signedYen(1200)).toBe("+1,200円");
    expect(signedYen(-500)).toBe("-500円");
    expect(percent(null)).toBe("—");
  });
});

describe("トークンの実績", () => {
  test("万・千でまとめる", () => {
    expect(tokens(15300)).toBe("約1.5万");
    expect(tokens(2400)).toBe("約2.4千");
    expect(tokens(800)).toBe("約800");
  });
  test("実績がなければ、未計測と書く", () => {
    expect(tokenUsage({ count: 0, input: 0, output: 0, total: 0 })).toBe(
      "トークン：未計測（このモデルの採点がまだありません）",
    );
    expect(tokenUsage({ count: 12, input: 13000, output: 2300, total: 15300 })).toBe(
      "トークン：1レースの採点で約1.5万（入力 約1.3万・出力 約2.3千、12件の平均）",
    );
  });
});

describe("買い目のオッズ", () => {
  const odds = { "1-4-5": 1234.5, "1-4-6": 50, "1-4-7": null };
  test("倍率を出し、取れなかった組は未取得にする", () => {
    expect(oddsText(odds, [1, 4, 5])).toBe("1,234.5倍");
    expect(oddsText(odds, [1, 4, 6])).toBe("50.0倍");
    expect(oddsText(odds, [1, 4, 7])).toBe("未取得");
    expect(oddsText(odds, [4, 1, 5])).toBe("未取得"); // 着順が違えば、別の組
  });
  test("払戻の幅は、取れた組だけで出す", () => {
    expect(payoutRange(odds, 100)).toBe("5,000円〜123,450円");
    expect(payoutRange({ "1-2-3": 44.8 }, 100)).toBe("4,480円");
    expect(payoutRange({ "1-2-3": null }, 100)).toBeNull();
  });
});

describe("馬場の表示", () => {
  test("馬場は、発表を読んだかどうかが分かるように書く", () => {
    const track = { venue: "中京", surface: "芝", going: "重", assumed: false, weather: "雨" };
    expect(goingText(track)).toBe("中京 芝：重（雨）");
    expect(goingText({ ...track, weather: "" })).toBe("中京 芝：重");
    expect(goingText({ ...track, going: "良", assumed: true, weather: "" })).toBe("中京 芝：良（仮）");
  });
});

describe("10万円以上の見込み", () => {
  test("割合を出し、分からないときは横線にする", () => {
    expect(chanceText(0.476)).toBe("48%");
    expect(chanceText(0)).toBe("0%");
    expect(chanceText(null)).toBe("—"); // オッズの発表前
    expect(chanceText(undefined)).toBe("—"); // 前に確定した買い目
  });
});

const race = (id: number, date: string, venue: string): RaceSummary => ({
  id,
  key: `${date}_${venue}${id}R`,
  date,
  venue,
  number: id,
  name: "",
  start_time: "",
  runners: 0,
  course: "",
  missing: 0,
  predicted: false,
  confidence: null,
  has_result: false,
});

describe("レースの分け方", () => {
  test("日付は新しい順、競馬場は届いた順にまとめる", () => {
    const races = [
      race(1, "2026-12-06", "中山"),
      race(2, "2026-12-06", "阪神"),
      race(3, "2026-12-05", "中京"),
      race(4, "2026-12-06", "中山"),
    ];
    const days = groupRaces(races);
    expect(days.map((day) => day.date)).toEqual(["2026-12-06", "2026-12-05"]);
    expect(days[0].venues.map((v) => [v.venue, v.races.map((r) => r.id)])).toEqual([
      ["中山", [1, 4]],
      ["阪神", [2]],
    ]);
  });
  test("レースは番号順（10Rは9Rの後）", () => {
    const races = [10, 11, 1, 9].map((n) => race(n, "2026-12-05", "阪神"));
    expect(groupRaces(races)[0].venues[0].races.map((r) => r.number)).toEqual([1, 9, 10, 11]);
  });
  test("レースがなければ空", () => expect(groupRaces([])).toEqual([]));
});

describe("レースの並び", () => {
  test("競馬場は届いた順のまま、その中を番号順にする", () => {
    const items = [
      { venue: "中京", number: 10 },
      { venue: "中京", number: 1 },
      { venue: "中山", number: 12 },
      { venue: "中山", number: 2 },
      { venue: "中京", number: 9 },
    ];
    expect(byRaceOrder(items).map((x) => `${x.venue}${x.number}`)).toEqual([
      "中京1",
      "中京9",
      "中京10",
      "中山2",
      "中山12",
    ]);
  });
});

describe("買うと見送りの分け方", () => {
  test("並びを保ったまま、買うと見送りに分ける", () => {
    const items = [
      { id: 1, skip: false },
      { id: 2, skip: true },
      { id: 3, skip: false },
    ];
    const { buy, skip } = splitBySkip(items);
    expect(buy.map((x) => x.id)).toEqual([1, 3]);
    expect(skip.map((x) => x.id)).toEqual([2]);
  });
});

describe("買い目の入力を助ける画面", () => {
  const ticket = (type: string, form: BetTicket["form"], columns: number[][], points = 2): BetTicket => ({
    type,
    form,
    columns,
    points,
    label: columns.map((c) => c.join(",")).join(" ／ "),
  });
  const rows = (...args: Parameters<typeof ticket>) =>
    ticketRows(ticket(...args)).map((row) => `${row.label}:${row.numbers.join(",")}`);

  test("3連単は、どの形でも着順ごとに分け、軸と相手を書く", () => {
    expect(
      rows(
        "3連単",
        "フォーメーション",
        [
          [4, 9],
          [7, 17],
          [7, 17],
        ],
        4,
      ),
    ).toEqual(["1着:4,9", "2着:7,17", "3着:7,17"]);
    expect(rows("3連単", "2・3着ながし", [[4, 9], [17], [14]])).toEqual([
      "1着（相手）:4,9",
      "2着（軸）:17",
      "3着（軸）:14",
    ]);
    expect(rows("3連単", "2着ながし", [[15, 17], [8], [15, 17]])).toEqual([
      "1着（相手）:15,17",
      "2着（軸）:8",
      "3着（相手）:15,17",
    ]);
    expect(rows("3連単", "通常", [[1], [2], [3]], 1)).toEqual(["1着:1", "2着:2", "3着:3"]);
  });

  test("ボックスと、着順のない券種", () => {
    const box = [1, 2, 3];
    expect(rows("3連単", "ボックス", [box, box, box], 6)).toEqual(["馬番:1,2,3"]);
    expect(rows("3連複", "軸1頭ながし", [[1], [2, 3, 4], [2, 3, 4]], 3)).toEqual(["軸:1", "相手:2,3,4"]);
    expect(rows("3連複", "軸2頭ながし", [[1], [2], [3, 4]])).toEqual(["軸:1,2", "相手:3,4"]);
    expect(rows("3連複", "フォーメーション", [[1], [2, 3], [2, 3, 4]], 3)).toEqual([
      "1頭目:1",
      "2頭目:2,3",
      "3頭目:2,3,4",
    ]);
    expect(rows("馬連", "通常", [[1], [2]], 1)).toEqual(["馬番:1,2"]);
    expect(rows("枠連", "通常", [[3], [3]], 1)).toEqual(["枠番:3,3"]);
    expect(rows("単勝", "通常", [[1, 5]])).toEqual(["馬番:1,5"]);
  });

  test("入力した数を数える。買い目が変わって、なくなった印は数えない", () => {
    const a = ticket(
      "3連単",
      "フォーメーション",
      [
        [4, 9],
        [7, 17],
        [7, 17],
      ],
      4,
    );
    const b = ticket("3連単", "2・3着ながし", [[4, 9], [17], [14]]);
    expect(progressOf([a, b], "")).toEqual({ done: 0, count: 2, donePoints: 0, points: 6 });
    const saved = toggleLine(toggleLine("", ticketKey(a)), "前の買い目");
    expect(progressOf([a, b], saved)).toEqual({ done: 1, count: 2, donePoints: 4, points: 6 });
    expect(progressOf([a, b], toggleLine(saved, ticketKey(a))).done).toBe(0);
  });

  test("印は、予想とレースごとに分けて残す", () => {
    expect(enteredKey(1, 23)).not.toBe(enteredKey(12, 3));
  });
});

describe("restoreForm", () => {
  const initial = {
    date: "",
    budget: 10000,
    spent: 0,
    provider: "claude" as const,
    style: "大穴狙い",
    types: ["3連単"],
    rescore: false,
  };

  test("前回の条件を戻す", () => {
    const saved = {
      ...initial,
      date: "2026-12-06",
      budget: 5000,
      style: "中穴狙い",
      types: ["3連単", "WIN5"],
    };
    expect(restoreForm(JSON.stringify(saved), initial)).toEqual(saved);
  });

  test("保存がない・壊れているときは初期値", () => {
    expect(restoreForm(null, initial)).toEqual(initial);
    expect(restoreForm("{壊れた", initial)).toEqual(initial);
    expect(restoreForm("[]", initial)).toEqual(initial);
  });

  test("型の合わない値と、知らない項目は使わない", () => {
    const saved = { budget: "多め", types: [1, 2], rescore: true, extra: 1 };
    expect(restoreForm(JSON.stringify(saved), initial)).toEqual({ ...initial, rescore: true });
  });
});

describe("restoreVideoForm", () => {
  const saved = { provider: "gemini" as const, model: "gemini-x", instruction: "短めに", hold: true };

  test("前回のAI・モデル・指示を戻す", () => {
    expect(restoreVideoForm(JSON.stringify(saved), "claude", ["claude", "gemini"])).toEqual(saved);
    expect(restoreVideoForm(JSON.stringify(saved), "claude", null)).toEqual(saved); // 選べるAIを確認中
  });

  test("保存がない・壊れているときは、予想と同じAI", () => {
    const first = { provider: "claude", model: "", instruction: "", hold: false };
    expect(restoreVideoForm(null, "claude", ["claude"])).toEqual(first);
    expect(restoreVideoForm("{壊れた", "claude", ["claude"])).toEqual(first);
  });

  test("残したAIが今は選べないなら、指示だけ残す", () => {
    expect(restoreVideoForm(JSON.stringify(saved), "claude", ["claude"])).toEqual({
      provider: "claude",
      model: "",
      instruction: "短めに",
      hold: true,
    });
  });
});

describe("restoreJobStatus", () => {
  test("前回選んだ絞り込みを戻す", () => {
    expect(restoreJobStatus("処理中")).toBe("処理中");
    expect(restoreJobStatus("")).toBe("");
  });

  test("保存がない・知らない値のときは「すべて」", () => {
    expect(restoreJobStatus(null)).toBe("");
    expect(restoreJobStatus("消えた状態")).toBe("");
  });
});

describe("プロンプトの一覧", () => {
  test("新しい版から順に並べ、版のない標準は最後。元の配列は変えない", () => {
    const listed = [null, 1, 2, 10].map((version) => ({ version, minor: 0 }) as PromptInfo);
    expect(newestFirst(listed).map((prompt) => prompt.version)).toEqual([10, 2, 1, null]);
    expect(listed[0].version).toBeNull();
  });

  test("マイナーバージョンは、元のメインバージョンのすぐ上に並べる", () => {
    const listed = [
      [1, 0],
      [1, 1],
      [1, 10],
      [2, 0],
    ].map(([version, minor]) => ({ version, minor }) as PromptInfo);
    expect(newestFirst(listed).map(versionLabel)).toEqual(["v2", "v1.10", "v1.1", "v1"]);
    expect(versionLabel({ version: null, minor: 0 } as PromptInfo)).toBe("—");
  });

  test("指示のやり取りの段階", () => {
    const talk = (values: Partial<PromptTalk>) =>
      ({ status: "完了", questions: [], ...values }) as PromptTalk;
    expect(talkStep(null)).toBe("new");
    expect(talkStep(talk({ status: "待ち" }))).toBe("moving");
    expect(talkStep(talk({ status: "処理中" }))).toBe("moving");
    expect(talkStep(talk({ status: "枠切れ" }))).toBe("stopped");
    expect(talkStep(talk({ questions: ["何文までにしますか？"] }))).toBe("asking");
    expect(talkStep(talk({}))).toBe("done");
  });

  test("前回開いたタブを戻す。保存がない・知らない値のときは「予想」", () => {
    expect(restorePromptTab("レース選び")).toBe("レース選び");
    expect(restorePromptTab("動画")).toBe("動画");
    expect(restorePromptTab(null)).toBe("予想");
    expect(restorePromptTab("消えたタブ")).toBe("予想");
  });

  test("「正しく読めている」とした言葉を候補から分け、押し直すと戻す", () => {
    const found = [{ word: "架空山" }, { word: "AI" }];
    const saved = toggleLine(toggleLine("", "AI"), "消えた言葉");
    expect(splitReadWell(found, saved)).toEqual([[{ word: "架空山" }], [{ word: "AI" }]]);
    expect(splitReadWell(found, toggleLine(saved, "AI"))).toEqual([found, []]);
    expect(splitReadWell(found, "")).toEqual([found, []]);
  });
});

describe("プロンプトの版の状態", () => {
  const version = (values: Partial<PromptInfo>) =>
    ({ id: 1, kind: "予想", hash: "a", note: "", active: false, challenger: false, ...values }) as PromptInfo;
  const current = {
    ...{ id: null, hash: "main" },
    challenger: { id: null, name: "挑戦.md", hash: "trial" },
  } as PickPromptInfo;

  test("予想は、使用中か下書きかを出す", () => {
    expect(stateOf(version({ active: true, note: "直した点" }), current)).toBe("✓ 使用中");
    expect(stateOf(version({ kind: "動画", active: true }), current)).toBe("✓ 使用中");
    expect(stateOf(version({ note: "直した点" }), current)).toBe("下書き（未使用）");
    expect(stateOf(version({}), current)).toBe("");
    expect(stateOf(version({ hash: "main" }), current)).toBe(""); // 予想の版は、本命にならない
  });

  test("レース選びは、今の版と中身が同じなら本命・挑戦と出す", () => {
    const pick = (hash: string, note = "") => version({ kind: "レース選び", hash, note });
    expect(pickRoleOf(pick("main"), current)).toBe("本命");
    expect(stateOf(pick("main", "直した点"), current)).toBe("✓ 本命");
    expect(stateOf(pick("trial"), current)).toBe("✓ 挑戦");
    expect(stateOf(pick("other", "直した点"), current)).toBe("下書き（未使用）");
    expect(stateOf(pick("main"), null)).toBe(""); // 今の版をまだ読み込んでいない
  });

  test("昇格した版と元の版は中身が同じでも、選んだほうだけを本命と出す", () => {
    const chosen = { id: 8, hash: "same", challenger: null } as PickPromptInfo;
    const pick = (id: number) => version({ kind: "レース選び", id, hash: "same" });
    expect([pick(7), pick(8)].map((prompt) => pickRoleOf(prompt, chosen))).toEqual([null, "本命"]);
  });

  test("詳細の画面の場所。版のない標準のファイルは default", () => {
    expect(promptPath(version({ id: 12 }))).toBe("/prompts/12");
    expect(promptPath(version({ id: null }))).toBe("/prompts/default");
  });
});

describe("headingsOf", () => {
  test("Markdownの見出しを、段と一緒に順に取り出す", () => {
    const text =
      "# 役割\n本文\n## A-1. 4項目\n- 馬場\n### 細則\n#タグ\n  # 字下げ\n```\n# コードの中\n```\n# D. 説明文";
    expect(headingsOf(text)).toEqual([
      { level: 1, text: "役割" },
      { level: 2, text: "A-1. 4項目" },
      { level: 3, text: "細則" },
      { level: 1, text: "字下げ" }, // 3文字までの字下げは見出し（「#タグ」は見出しではない）
      { level: 1, text: "D. 説明文" },
    ]);
  });

  test("見出しがなければ空", () => {
    expect(headingsOf("ただのメモ")).toEqual([]);
  });
});

describe("Xへの投稿", () => {
  const race = { date: "2026-12-06", venue: "中京", number: 11, name: "チャンピオンズカップ" };
  const names: Record<number, string> = {
    3: "ソラノ",
    8: "ウミノ",
    11: "ヤマノ",
    1: "カワノ",
    5: "モリノ",
    7: "ハナノ",
  };
  const prediction = {
    marks: { "◎": [3], "○": [8], "▲": [11], "△": [1, 5], "☆": [7], 注: [] },
    scored: Object.entries(names).map(([umaban, name]) => ({ umaban: Number(umaban), name })),
    plan: { confidence: "中", points: 23, amount: 2300, skip: false, skip_reason: "" },
    volatility: { level: "高" },
  };

  test("日本語は2、英数字は1と数える", () => {
    expect(xLength("abc")).toBe(3);
    expect(xLength("競馬")).toBe(4);
    expect(xLength("◎3")).toBe(3); // 記号の「◎」も2
  });

  test("印・自信度・買い目を入れる", () => {
    const text = postText(race, prediction);
    expect(text.split("\n")[0]).toBe("【12/6 中京11R チャンピオンズカップ】");
    expect(text).toContain("◎3 ソラノ");
    expect(text).toContain("△1,5");
    expect(text).toContain("自信度：中／波乱度：高");
    expect(text).toContain("3連単 23点（2,300円）");
    expect(text).toContain("#競馬予想");
    expect(xLength(text)).toBeLessThanOrEqual(X_MAX);
  });

  test("見送りのときは、その理由を書く", () => {
    const text = postText(race, {
      ...prediction,
      plan: { ...prediction.plan, skip: true, skip_reason: "自信度が低い" },
    });
    expect(text).toContain("見送り（自信度が低い）");
    expect(text).not.toContain("23点");
  });

  test("長すぎるときは、大事でない行から削って上限に収める", () => {
    const long = { ...race, name: "あ".repeat(60) };
    const longNames = Object.fromEntries(Object.keys(names).map((u) => [u, "い".repeat(9)]));
    const text = postText(long, {
      ...prediction,
      scored: Object.entries(longNames).map(([umaban, name]) => ({ umaban: Number(umaban), name })),
    });
    expect(xLength(text)).toBeLessThanOrEqual(X_MAX);
    expect(text).toContain("◎3"); // 本命と買い目は残す
    expect(text).toContain("3連単 23点");
  });

  test("それでも長いときは、馬名を省き、レース名を短くする", () => {
    const text = postText({ ...race, name: "あ".repeat(200) }, prediction);
    expect(xLength(text)).toBeLessThanOrEqual(X_MAX);
    expect(text).toMatch(/^【12\/6 中京11R あ+…】\n◎3\n/);
    expect(text).toContain("3連単 23点");
  });

  test("投稿画面のURLに文を入れる", () => {
    expect(postIntentUrl("◎3 #競馬予想")).toBe(
      "https://x.com/intent/post?text=%E2%97%8E3%20%23%E7%AB%B6%E9%A6%AC%E4%BA%88%E6%83%B3",
    );
  });
});

describe("動画と一緒にポストする文", () => {
  const url = "https://youtu.be/vid12345678";
  const race = {
    venue: "中京",
    number: 6,
    name: "架空特別",
    marks: {
      "◎": [[3, "ソラノ"]],
      "○": [[8, "ウミノ"]],
      "▲": [[11, "ヤマノ"]],
      "△": [
        [1, "カワノ"],
        [5, "モリノ"],
      ],
    } as Record<string, [number, string][]>,
    types: ["3連単"],
    points: 29,
    amount: 2900,
    result: null,
  };
  const facts: VideoPostFacts = {
    date: "2026-12-12",
    style: "大穴狙い",
    results: false,
    kind: "予想",
    races: [race],
    win5: null,
    amount: 2900,
    total: null,
  };

  test("1レースなら、印と馬名、買い目をくわしく書く", () => {
    expect(videoPostText(facts)).toBe(
      [
        "【12/12 競馬予想・大穴狙い】",
        "中京6R 架空特別",
        "◎3 ソラノ",
        "○8 ウミノ",
        "▲11 ヤマノ",
        "△1,5",
        "3連単 29点（2,900円）",
        "#競馬予想",
        "▼解説動画",
      ].join("\n"),
    );
  });

  test("何レースもあるときは、1レースを1行で書き、合計を足す", () => {
    const text = videoPostText({
      ...facts,
      races: [race, { ...race, number: 7 }],
      win5: { points: 12, amount: 1200, result: null },
      amount: 7000,
    });
    expect(text).toContain("中京6R ◎3 ソラノ ○8 ▲11 3連単 29点\n中京7R ◎3");
    expect(text).toContain("WIN5 12点（1,200円）\n合計 7,000円");
  });

  test("レースは、競馬場ごとに番号の順に並べる", () => {
    const at = (venue: string, number: number) => ({ ...race, venue, number });
    const races = [at("中京", 10), at("阪神", 2), at("中京", 9)];
    const text = videoPostText({ ...facts, races });
    expect(text.match(/(中京|阪神)\d+R/g)).toEqual(["中京9R", "中京10R", "阪神2R"]);
  });

  test("予想と結果の動画は、当たり外れと収支を書く", () => {
    const text = videoPostText({
      ...facts,
      results: true,
      kind: "予想と結果",
      races: [
        { ...race, result: { hit: true, payout: 12340 } },
        { ...race, number: 7, result: { hit: false, payout: 0 } },
        { ...race, number: 8 },
      ],
      total: { profit: 6540, roi: 212.8, waiting: 1 },
    });
    expect(text).toContain("【12/12 予想と結果・大穴狙い】");
    expect(text).toMatch(
      /中京6R .*的中 12,340円\n中京7R .*不的中\n中京8R .*結果待ち\n収支 \+6,540円（回収率212.8%）/,
    );
  });

  test("負けたときも、収支をそのまま書く", () => {
    const text = videoPostText({
      ...facts,
      results: true,
      kind: "予想と結果",
      races: [{ ...race, result: { hit: false, payout: 0 } }],
      total: { profit: -2900, roi: 0, waiting: 0 },
    });
    expect(text).toContain("不的中");
    expect(text).toContain("収支 -2,900円（回収率0%）");
  });

  test("答え合わせと反省の動画は、種類の名前を見出しに書く", () => {
    const text = videoPostText({ ...facts, results: true, kind: "答え合わせと反省" });
    expect(text).toContain("【12/12 答え合わせと反省・大穴狙い】");
    expect(text).toContain("結果待ち");
  });

  test("レースが多くても、URLを付けて上限に収まる", () => {
    for (let n = 1; n <= 36; n++) {
      const races = Array.from({ length: n }, (_, i) => ({ ...race, number: i + 1, name: "あ".repeat(40) }));
      const text = withUrl(videoPostText({ ...facts, races, amount: 2900 * n }), url);
      expect(xLength(text)).toBeLessThanOrEqual(X_MAX);
      expect(text).toContain("中京1R");
      expect(text.endsWith(url)).toBe(true);
    }
  });

  test("URLは、長さに関係なく23と数える", () => {
    expect(xLength(url)).toBe(23);
    expect(xLength(`あ\n${url}`)).toBe(26);
  });
});

describe("pageCount", () => {
  test("端数は1ページに切り上げる。0件でも1ページ", () => {
    expect(pageCount(0, 15)).toBe(1);
    expect(pageCount(15, 15)).toBe(1);
    expect(pageCount(16, 15)).toBe(2);
  });
});

describe("japaneseDate", () => {
  test("文の中の日付を、年月日の書き方にそろえる", () => {
    expect(japaneseDate("2026-12-06")).toBe("2026年12月6日");
    expect(japaneseDate("中京 2026-12-13 の結果")).toBe("中京 2026年12月13日 の結果");
  });
  test("日付でないものは変えない", () => {
    for (const text of ["", "全期間", "2025-01", "1-2-3", "2026年12月6日"])
      expect(japaneseDate(text)).toBe(text);
  });
});

describe("minutes", () => {
  test("動画の長さを、分と秒で出す", () => {
    expect(minutes(108.4)).toBe("1分48秒");
    expect(minutes(59.7)).toBe("1分00秒"); // 「0分60秒」にしない
    expect(minutes(null)).toBe("");
  });
});

describe("dateTime", () => {
  test("日本時間で、年月日と時分を出す", () => {
    expect(dateTime("2026-12-09T11:05:00+00:00")).toBe("2026/12/09 20:05");
    expect(dateTime("2026-12-31T15:00:00Z")).toBe("2027/01/01 00:00"); // 日付が変わる
  });
});

describe("これまでの予想", () => {
  const plan = (id: number, date: string, locked = false): DayPlanSummary => ({
    id,
    date,
    locked,
    stage: "完了",
    config: {
      budget: 10000,
      spent: 0,
      provider: "claude",
      style: "大穴狙い",
      types: ["3連単"],
      rescore: false,
    },
  });
  const ids = (plans: DayPlanSummary[]) => plans.map((x) => x.id);

  test("前日・当日と、これからの日はそのまま、それより前は過去に分ける", () => {
    const plans = [
      plan(5, "2026-12-14"),
      plan(4, "2026-12-13"),
      plan(3, "2026-12-12"),
      plan(2, "2026-12-11"),
    ];
    const { recent, past } = splitPlans(plans, new Date("2026-12-13T12:00:00+09:00"));
    expect(ids(recent)).toEqual([5, 4, 3]);
    expect(ids(past)).toEqual([2]);
  });
  test("日付は日本時間で数える", () => {
    const plans = [plan(1, "2026-12-12")];
    // 日本ではまだ13日の23:59 と、14日の0:00
    expect(ids(splitPlans(plans, new Date("2026-12-13T14:59:00Z")).past)).toEqual([]);
    expect(ids(splitPlans(plans, new Date("2026-12-13T15:00:00Z")).past)).toEqual([1]);
  });
  test("過去は開催日の新しい順。同じ日は新しい予想から", () => {
    const plans = [plan(4, "2026-12-05"), plan(2, "2026-12-06"), plan(3, "2026-12-05")];
    const { past } = splitPlans(plans, new Date("2026-12-13T12:00:00+09:00"));
    expect(ids(past)).toEqual([2, 4, 3]);
  });
  test("確定したものは名前で分かる", () => {
    expect(planLabel(plan(1, "2026-12-06", true))).toBe("2026年12月6日 大穴狙い Claude（確定）");
  });
});

describe("URLに残す値", () => {
  test("一部だけを変え、ほかの項目は残す", () => {
    expect(withQuery("?date=2099-12-06&venue=A", { venue: "B" })).toBe("?date=2099-12-06&venue=B");
    expect(withQuery("?plan=1", { plan: null })).toBe("");
  });
  test("予想の番号は、正の整数だけを読む", () => {
    expect(planIdOf("12")).toBe(12);
    for (const bad of [null, "", "0", "-1", "1.5", "abc", "1/../2", "1".repeat(30)])
      expect(planIdOf(bad)).toBeNull();
  });
  test("答え合わせの日付は、all なら全期間、読めなければ直前の開催日", () => {
    expect(reviewDate("2099-12-06", "2099-12-07")).toBe("2099-12-06");
    expect(reviewDate("all", "2099-12-07")).toBe("");
    expect(reviewDate("abc", "2099-12-07")).toBe("2099-12-07");
    expect(reviewDate(null, null)).toBeNull(); // 直前の開催日を読み込み中
  });
  test("動画の設定のタブは、読めなければ最初の「読み方」", () => {
    expect(videoTab("layouts")).toBe("layouts");
    expect(videoTab("sound")).toBe("sound");
    expect(videoTab("abc")).toBe("readings");
    expect(videoTab(null)).toBe("readings");
    expect(isCurrent("/video/settings", "/video")).toBe(true);
  });
  test("詳細の画面も、メニューの項目に入る", () => {
    expect(isCurrent("/races/3", "/")).toBe(true);
    expect(isCurrent("/video/15", "/video")).toBe(true);
    expect(isCurrent("/videos", "/video")).toBe(false);
    expect(isCurrent("/day", "/")).toBe(false);
  });
});

describe("見送ったレースのまとめ", () => {
  test("理由ごとに、多い順でまとめる", () => {
    const items = ["発走済み", "予算", "予算"].map((skip_reason, id) => ({ id, skip_reason }));
    expect(groupBySkipReason(items).map((x) => [x.reason, x.items.map((i) => i.id)])).toEqual([
      ["予算", [1, 2]],
      ["発走済み", [0]],
    ]);
  });
  test("足りない予算は、残りの予算を引いて出す", () => {
    expect(extraBudget([{ amount: 2300 }, { amount: 2700 }], 1800)).toBe(3200);
    expect(extraBudget([{ amount: 1000 }], 1800)).toBe(0);
  });
});

describe("収支の推移のグラフ", () => {
  test("目盛りは0円を含み、全部の値が入る", () => {
    expect(yenTicks([-3000, -11800])).toEqual([-15000, -10000, -5000, 0]);
    expect(yenTicks([76630])).toEqual([0, 20000, 40000, 60000, 80000]);
    expect(yenTicks([-2000, 3000])).toEqual([-2000, 0, 2000, 4000]);
    expect(yenTicks([0])).toEqual([0, 100]); // 収支が0円だけでも描ける
  });
  test("日付は、最後の日を残して間引く", () => {
    expect(labelIndexes(3, 10)).toEqual([0, 1, 2]);
    expect(labelIndexes(10, 4)).toEqual([0, 3, 6, 9]);
    expect(labelIndexes(1, 0)).toEqual([0]);
  });
  test("答え合わせのタブは、読めない値なら「成績」", () => {
    expect(reviewTab("score")).toBe("score");
    expect(reviewTab(null)).toBe("money");
    expect(reviewTab("x")).toBe("money");
  });
});

describe("台本のセリフ", () => {
  const z = { speaker: "ずんだもん" as const, text: "一" };
  const m = { speaker: "四国めたん" as const, text: "二" };
  test("上下に動かす。端では変えない", () => {
    expect(moved([z, m], 0, 1)).toEqual([m, z]);
    expect(moved([z, m], 0, -1)).toEqual([z, m]);
    expect(moved([z, m], 1, 1)).toEqual([z, m]);
  });
  test("足すと、直前と違う人の空のセリフが入る", () => {
    expect(added([z, m], 0)).toEqual([z, { speaker: "四国めたん", text: "" }, m]);
    expect(added([z, m], 1)[2].speaker).toBe("ずんだもん");
  });
  test("試し見は、場面の順にセリフを並べ、空のセリフを飛ばす", () => {
    const scenes = ["a", "b"].map((id) => ({ id, heading: `見出し${id}`, table: [] }));
    const script = { title: "", scenes: { b: [m], a: [z, { ...z, text: " " }] } };
    expect(spokenLines(scenes, script)).toEqual([
      { ...z, scene: "a", heading: "見出しa" },
      { ...m, scene: "b", heading: "見出しb" },
    ]);
  });
});

describe("レースの検索", () => {
  test("URLの条件を読み、読めない値と空の条件は渡さない", () => {
    const query = new URLSearchParams("year=2026&month=12&date=abc&number=11&payout=100000&page=2&open=3");
    const read = { year: "2026", month: "12", date: "", venue: "", number: "11", payout: "100000" };
    expect(conditionsOf(query, RESULT_CONDITIONS)).toEqual(read);
    expect(searchQuery(query, RESULT_CONDITIONS)).toBe("?year=2026&month=12&number=11&payout=100000&page=2");
    const bad = new URLSearchParams("year=26&month=13&number=13&payout=0&page=0");
    expect(searchQuery(bad, RESULT_CONDITIONS)).toBe("");
  });
  test("出馬表にない条件（レース・配当）は、URLにあっても使わない", () => {
    const query = new URLSearchParams("year=2026&number=11&payout=100000");
    expect(searchQuery(query, CARD_CONDITIONS)).toBe("?year=2026");
  });
  test("条件を変えると、最初のページの一覧に戻る。年か月を変えたら開催日も外す", () => {
    expect(conditionChange("venue", "中京")).toEqual({ venue: "中京", page: null, open: null });
    expect(conditionChange("year", "2025")).toEqual({ year: "2025", date: null, page: null, open: null });
    expect(conditionChange("month", "")).toEqual({ month: null, date: null, page: null, open: null });
  });
  test("開催日・会場・レースがそろえば、年と月がなくても1レースに決まる", () => {
    const chosen = { year: "", month: "", date: "2026-12-13", venue: "中京", number: "11", payout: "" };
    expect(pointsToOneRace(chosen)).toBe(true);
    for (const key of ["date", "venue", "number"])
      expect(pointsToOneRace({ ...chosen, year: "2026", [key]: "" })).toBe(false);
  });
  test("選んだ値は、選べる一覧になくても消さない", () => {
    expect(withChosen(["中山"], "札幌")).toEqual(["中山", "札幌"]);
    expect(withChosen(["中山"], "中山")).toEqual(["中山"]);
    expect(withChosen(["中山"], "")).toEqual(["中山"]);
  });
});
