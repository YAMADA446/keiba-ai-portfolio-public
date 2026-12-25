import { expect, test } from "@playwright/test";

import { japaneseDate } from "../lib/format";
test("主な画面が開き、だめなMarkdownは断られる", async ({ page }) => {
  const errs: string[] = [];
  page.on("pageerror", (e) => errs.push(e.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "レース一覧" })).toBeVisible();
  await page.getByText("Markdownを取り込む").click(); // ふだん使わないので、閉じてある
  await page.getByLabel("出馬表のMarkdown").fill("# だめ");
  await page.getByRole("button", { name: "取り込む" }).click();
  await expect(page.locator("p[role=alert]")).toContainText("見出しがありません");
  for (const [l, h] of [
    ["1日の予想", "1日の予想"],
    ["答え合わせ", "答え合わせ"],
    ["処理の状況", "処理の状況"],
  ]) {
    await page.getByRole("link", { name: l }).click();
    await expect(page.getByRole("heading", { name: h, exact: true })).toBeVisible();
  }
  expect(errs).toEqual([]);
});
test("レース詳細が開く", async ({ page }) => {
  await page.goto("/");
  const link = page.locator("td a").first();
  await page.waitForTimeout(1500);
  test.skip((await link.count()) === 0, "レースがない");
  await link.click();
  await expect(page.getByRole("heading", { name: "結果を入れる" })).toBeVisible();
});
test("券種を選ばないと予想できない", async ({ page }) => {
  await page.goto("/day");
  const go = page.getByRole("button", { name: "この条件で予想する" });
  await page.getByLabel("日付").fill("2026-12-06");
  await expect(go).toBeEnabled();
  await page.getByLabel("3連単", { exact: true }).uncheck();
  await expect(go).toBeDisabled();
  // 1日の予想で選べる券種は、3連単とWIN5だけ（b438206 で仕様を変えた）
  await expect(page.getByLabel("単勝", { exact: true })).toHaveCount(0);
  await page.getByLabel("WIN5", { exact: true }).check();
  await page.getByRole("radio", { name: /大穴狙い/ }).check();
  await expect(go).toBeEnabled();
});

test("前の入力欄で残った0円の予算は、初期値に戻す", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("keiba.dayForm", JSON.stringify({ budget: 0 })));
  await page.goto("/day");
  await expect(page.getByLabel("3連単", { exact: true })).toBeVisible();
  await expect(page.getByLabel("予算（円）", { exact: true })).toHaveValue("10000");
});

test("予算は、キーボードで打てる", async ({ page }) => {
  await page.goto("/day");
  const budget = page.getByLabel("予算（円）", { exact: true });
  await expect(page.getByLabel("3連単", { exact: true })).toBeVisible(); // 条件を戻し終わるまで待つ
  await budget.click();
  await budget.press("ControlOrMeta+a");
  await budget.press("Backspace");
  await expect(budget).toHaveValue(""); // 空にしても0が残らない
  await budget.pressSequentially("5000");
  await expect(budget).toHaveValue("5000");
  await budget.press("ArrowUp");
  await expect(budget).toHaveValue("5100");
  await page.getByRole("button", { name: "予算（円）を100円減らす" }).click();
  await expect(budget).toHaveValue("5000");
  await budget.fill("３０００"); // 日本語入力のまま打った数字
  await budget.blur();
  await expect(budget).toHaveValue("3000");
  await budget.fill("");
  await budget.blur();
  await expect(budget).toHaveValue("3000");
});

test("デモでは、評価表と答え合わせの比較が見える", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  await page.goto("/");
  await expect(page.getByText("すべて架空です")).toBeVisible();
  await page.locator("td a").first().click();
  await expect(page.getByRole("heading", { name: "評価表（確定済み）" })).toBeVisible();
  await page.goto("/review");
  await page.getByRole("tab", { name: "採点の当たり具合" }).click();
  await expect(page.getByRole("cell", { name: "これまでの計算式" }).first()).toBeVisible();
  // 結果を集めるボタン。本物のJRAに接続しないよう、押さない
  const finished = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000);
  const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo" }).format(finished);
  // 日付の初期値は、直前の開催日（デモでは1週間前。明日の開催日は選ばない）
  await expect(page.getByLabel("日付（空なら全期間）")).toHaveValue(day);
  await expect(page.getByRole("heading", { name: `${japaneseDate(day)}の結果` })).toBeVisible();
  await expect(page.getByText(/レース中、\d+レースの結果があります/)).toBeVisible();
  await expect(page.getByRole("button", { name: "結果を集めて答え合わせをする" })).toBeEnabled();
  await page.goto("/day");
  // 1週間前の予想は「過去予想」に、明日の予想はボタンに出る
  await expect(page.getByRole("button", { name: /大穴狙い Claude$/ })).toBeVisible();
  const past = page.getByLabel("過去予想");
  await past.selectOption({ index: 1 });
  await expect(page.getByRole("heading", { name: "この買い目の結果" })).toBeVisible();
  await expect(past.locator("option:checked")).toContainText("（確定）");
  await expect(page.getByRole("button", { name: "最初からやり直す" })).toBeVisible();
});

test("プロンプトは種類別のタブの一覧から、詳細の画面を開く", async ({ page }) => {
  // 本物の版に触れないよう、架空の返事に差し替える
  const version = (id: number, kind: string, name: string) => ({
    ...{
      id,
      kind,
      name,
      version: id,
      parent_id: null,
      hash: `h${id}`,
      chars: 1234,
      minor: 0,
      promotable: false,
    },
    ...{ created: "2026-12-12T10:00:00+00:00", active: true, challenger: false },
    ...{ reason: `${name}の理由`, note: `${name}で変えた点` },
  });
  await page.route(/\/api\/prompts(\?.*)?$/, (route) => {
    const kind = new URL(route.request().url()).searchParams.get("kind");
    if (kind === "動画") return route.fulfill({ json: [version(3, "動画", "架空の台本.md")] });
    return route.fulfill({
      json: kind ? [version(2, "レース選び", "架空の選び方.md")] : [version(1, "予想", "架空の予想.md")],
    });
  });
  await page.route("**/api/prompts/2.md", (route) => route.fulfill({ body: "# 架空の見出し\n架空の本文" }));
  await page.route("**/api/picks/prompt", (route) =>
    route.fulfill({
      json: {
        id: 2,
        name: "架空の選び方.md",
        hash: "h2",
        problem: "",
        challenger: null,
        challenger_problem: "",
      },
    }),
  );
  await page.goto("/prompts");
  await expect(page.getByRole("heading", { name: "予想のプロンプトを取り込む" })).toBeVisible();
  await page.getByRole("tab", { name: "荒れるレースの選び方" }).click();
  await expect(page.getByRole("heading", { name: "予想のプロンプトを取り込む" })).toBeHidden();
  await expect(page.getByText("架空の選び方.mdで変えた点")).toHaveCount(0); // 一覧には中身を出さない
  await page.getByRole("link", { name: "架空の選び方.md" }).click();
  await expect(page).toHaveURL(/\/prompts\/2$/);
  await expect(page.getByRole("heading", { name: "架空の選び方.md" })).toBeVisible();
  await expect(page.getByText("架空の選び方.mdの理由")).toBeVisible();
  await expect(page.getByText("架空の選び方.mdで変えた点")).toBeVisible();
  await expect(page.getByText("架空の本文")).toBeVisible();
  await page.getByRole("link", { name: "← プロンプトの一覧へ戻る" }).click();
  await expect(page.getByRole("tab", { name: "荒れるレースの選び方" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

test("長いプロンプトの本文が、枠と次の欄にはみ出さない", async ({ page }) => {
  const version = {
    ...{ id: 2, kind: "レース選び", name: "架空の長い版.md", version: 2, parent_id: null, hash: "h2" },
    ...{ chars: 1234, minor: 0, promotable: false, active: false, challenger: false },
    ...{ created: "2026-12-12T10:00:00+00:00", reason: "架空の理由", note: "" },
  };
  await page.route(/\/api\/prompts(\?.*)?$/, (route) => route.fulfill({ json: [version] }));
  const body = Array.from({ length: 200 }, (_, index) => `架空の本文 ${index + 1}行目`).join("\n");
  await page.route("**/api/prompts/2.md", (route) => route.fulfill({ body }));
  await page.goto("/prompts/2");
  const preview = page.getByRole("region", { name: "架空の長い版.mdのプレビュー" });
  await expect(preview).toContainText("架空の本文 200行目");
  // 枠の高さが中身より小さいと、本文が次の欄に重なる
  expect(await preview.evaluate((box) => box.scrollHeight - box.clientHeight)).toBeLessThanOrEqual(1);
});

test("レース選びの版をファイルから取り込める。取り込むだけで本命・挑戦は変えない", async ({
  page,
  baseURL,
}) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  // 保存は架空の返事に差し替え、送った中身だけを確かめる
  const sent: unknown[] = [];
  await page.route("**/api/prompts", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    sent.push(route.request().postDataJSON());
    return route.fulfill({ json: { id: 99, hash: "h99", version: 9 } });
  });
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => {
    dialogs.push(dialog.message());
    void dialog.accept();
  });
  await page.goto("/prompts");
  await page.getByRole("tab", { name: "荒れるレースの選び方" }).click();
  const file = page.getByLabel("取り込む選び方のファイル");
  const button = page.getByRole("button", { name: "新しい版として取り込む" });
  await file.setInputFiles({
    name: "だめ.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("- 先頭が記号"),
  });
  await expect(page.getByText("先頭を「-」にしないでください")).toBeVisible();
  await expect(button).toBeDisabled();
  await file.setInputFiles({
    name: "架空の選び方Ver.2.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# 役割\n頭数が多いレースを選ぶ。\n"),
  });
  await expect(page.getByText("✓ レース選びに使えます")).toBeVisible();
  await button.click();
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({ kind: "レース選び", name: "架空の選び方Ver.2.md" });
  expect(dialogs[0]).toContain("本命・挑戦は変わりません");
});

test("動画の台本のプロンプトは、初版から一覧に入っている", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  await page.goto("/prompts");
  await page.getByRole("tab", { name: "動画の台本" }).click();
  await expect(page.getByRole("heading", { name: "動画の台本のプロンプトの一覧" })).toBeVisible();
  await expect(page.getByRole("button", { name: "新しい版として取り込む" })).toBeDisabled();
  await page.getByRole("link", { name: "解説動画の台本Ver.1.0.md" }).click();
  await expect(page.getByText("✓ 使用中")).toBeVisible();
  await expect(page.getByText("あなたは、競馬予想アプリの予想をまとめる動画の台本作家です。")).toBeVisible();
  await page.getByRole("link", { name: "← プロンプトの一覧へ戻る" }).click();
  // 使えないファイルは、理由を出して取り込ませない（保存はしない）
  await page
    .getByLabel("取り込む動画の台本のファイル")
    .setInputFiles({ name: "だめ.md", mimeType: "text/markdown", buffer: Buffer.from("# だけ") });
  await expect(page.getByText("「守ること」の見出しがありません")).toBeVisible();
  await expect(page.getByRole("button", { name: "新しい版として取り込む" })).toBeDisabled();
});

test("指示を書くと、AIの質問に答えて、マイナーバージョンができる", async ({ page }) => {
  // 本物のAIと版に触れないよう、やり取りは架空の返事に差し替える
  const base = { id: 1, label: "v1", name: "架空の台本.md" };
  const empty = { error: "", provider: "claude", base, questions: [], summary: "", held: [], draft: null };
  let talk: object | null = null;
  const sent: unknown[] = [];
  await page.route("**/api/health", (route) =>
    route.fulfill({
      json: {
        ai: {
          ...{ alive: true, paid_key: false, max_usd: 1 },
          providers: [{ id: "claude", name: "Claude", problem: "", paused: false, connected: true }],
        },
      },
    }),
  );
  await page.route("**/api/prompt-edits", (route) => {
    if (route.request().method() === "GET")
      return route.fulfill({ json: { 予想: null, レース選び: null, 動画: talk } });
    sent.push(route.request().postDataJSON());
    const turns = [{ who: "user", text: "短くして" }];
    talk = { ...empty, id: 10, status: "完了", turns, questions: ["1人何文までにしますか？"] };
    return route.fulfill({ json: { job: 10 } });
  });
  await page.route("**/api/prompt-edits/10/reply", (route) => {
    sent.push(route.request().postDataJSON());
    const turns = [
      { who: "user", text: "短くして" },
      { who: "ai", questions: ["1人何文までにしますか？"] },
      { who: "user", text: "2文まで" },
    ];
    const draft = { id: 2, label: "v1.1", name: "架空の台本（v1.1）.md" };
    talk = {
      ...empty,
      id: 11,
      status: "完了",
      turns,
      summary: "2文までにしました",
      held: ["色の指定"],
      draft,
    };
    return route.fulfill({ json: { job: 11 } });
  });
  await page.goto("/prompts");
  await page.getByRole("tab", { name: "動画の台本" }).click();
  const panel = page.getByRole("tabpanel", { name: "動画の台本" });
  await expect(panel.getByRole("button", { name: "この指示で直す" })).toBeDisabled(); // 空では送れない
  await panel.getByLabel(/修正の指示/).fill("短くして");
  await panel.getByRole("button", { name: "この指示で直す" }).click();
  await expect(panel.getByText("1人何文までにしますか？")).toBeVisible();
  await panel.getByLabel(/質問への答え/).fill("2文まで");
  await panel.getByRole("button", { name: "答えて続ける" }).click();
  await expect(panel.getByText("v1.1 の下書きができました")).toBeVisible();
  await expect(panel.getByText("色の指定")).toBeVisible();
  await expect(panel.getByLabel(/修正の指示/)).toHaveValue(""); // 次の指示を書ける
  expect(sent).toMatchObject([{ target: "動画", prompt_id: null, text: "短くして" }, { text: "2文まで" }]);
});

test("動画の一覧は状態だけを出し、題名から詳細の画面を開く", async ({ page }) => {
  // 本物の動画と YouTube に触れないよう、架空の返事に差し替える
  const title = "【2099年12月6日】架空の大穴狙いの予想と結果！長い題名は一覧の中で折り返して出すのだ";
  const base = {
    ...{ results: true, kind: "予想と結果", description: "", duration: null, script: null, prompt: null },
    ...{ layout: "", edited: false, pending: false },
    ...{
      provider: "claude",
      model: "Opus 5.5",
      created: "2026-12-12T10:00:00+00:00",
      file: false,
      title: "",
    },
  };
  const done = {
    ...{ ...base, id: 2, title, file: true, duration: 108, state: "完成", detail: "" },
    ...{ instruction: "架空の指示", description: "架空の説明欄" },
    script: { title, scenes: { opening: [{ speaker: "ずんだもん", text: "架空のセリフなのだ" }] } },
  };
  const failed = { ...base, id: 1, state: "失敗", detail: "架空の失敗の理由", instruction: "" };
  const extra = { plan_id: 1, date: "2099-12-06", busy: false };
  const config = { style: "大穴狙い", types: ["3連単"], provider: "claude" };
  const plan = {
    ...{ id: 1, date: "2099-12-06", stage: "完了", message: "", config, settlement: null },
    locked: { total: 100 },
  };
  const draft = {
    ...{ title, description: "架空の説明欄", tags: [], privacy: "private" },
    ...{ category: "17", playlist_id: "", channel_id: "" },
  };
  await page.route("**/api/plans", (route) => route.fulfill({ json: [plan] }));
  await page.route("**/api/plans/1", (route) => route.fulfill({ json: plan }));
  await page.route("**/api/plans/1/videos", (route) => route.fulfill({ json: [done, failed] }));
  await page.route("**/api/videos/*", (route) =>
    route.fulfill({ json: { ...(route.request().url().endsWith("/2") ? done : failed), ...extra } }),
  );
  await page.route("**/api/videos/*/youtube", (route) =>
    route.fulfill({ json: { video: { ...done, ...extra }, draft, post: null, thumbnail: "", uploads: [] } }),
  );
  let rendered = 0;
  await page.route("**/api/videos/2/render", (route) => {
    rendered += 1;
    return route.fulfill({ json: { job: 1 } });
  });

  await page.setViewportSize({ width: 1200, height: 900 });
  await page.goto("/video");
  const link = page.getByRole("link", { name: title });
  await expect(link).toBeVisible();
  // 一覧には、指示・失敗の理由・操作を出さない。表は横にはみ出さない
  await expect(page.getByText("架空の指示")).toHaveCount(0);
  await expect(page.getByText("架空の失敗の理由")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "動画だけ作り直す" })).toHaveCount(0);
  const table = page.locator(".scroll", { has: link });
  expect(await table.evaluate((box) => box.scrollWidth <= box.clientWidth)).toBe(true);

  await link.click();
  await expect(page).toHaveURL(/\/video\/2$/);
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await expect(page.getByRole("cell", { name: "架空の指示" })).toBeVisible();
  await expect(page.getByRole("link", { name: "ダウンロード" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "YouTube に上げる" })).toBeVisible();
  await page.getByText("台本", { exact: true }).click();
  await expect(page.getByText("ずんだもん：架空のセリフなのだ")).toBeVisible();
  await page.getByRole("button", { name: "動画だけ作り直す" }).click();
  await expect.poll(() => rendered).toBe(1);

  // 失敗した動画も開ける。理由が出て、上げる欄は出ない
  await page.getByRole("link", { name: "← 動画の一覧へ戻る" }).click();
  await page.getByRole("link", { name: "（題名はまだありません）" }).click();
  await expect(page.getByText("架空の失敗の理由")).toBeVisible();
  await expect(page.getByRole("heading", { name: "YouTube に上げる" })).toHaveCount(0);
});

test("取消の欄は登録済みの馬番を出し、外すときは確かめる", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  await page.goto("/");
  await page.locator("td a").first().click();
  const field = page.getByLabel(/取消・除外の馬番/);
  const save = page.getByRole("button", { name: "取消を反映" });
  await expect(field).toHaveValue("");
  await expect(save).toBeDisabled(); // 変えていなければ押せない
  await field.fill("3, 5");
  await save.click();
  await expect(page.getByText("（取消）")).toHaveCount(2);
  await page.reload();
  await expect(field).toHaveValue("3,5");
  await field.fill("5");
  let asked = "";
  page.once("dialog", (dialog) => {
    asked = dialog.message();
    void dialog.dismiss();
  });
  await save.click();
  expect(asked).toContain("3番");
  await expect(page.getByText("（取消）")).toHaveCount(2); // やめたら、そのまま残る
  await field.fill("");
  page.once("dialog", (dialog) => void dialog.accept());
  await save.click();
  await expect(page.getByText("（取消）")).toHaveCount(0);
});

test("答え合わせは、確定した買い目を先に出し、通信が直ればエラーを消す", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  let broken = true;
  await page.route(/\/api\/(review|revisions|picks\/stats)(\?.*)?$/, (route) =>
    broken ? route.fulfill({ status: 500, json: { detail: "架空の失敗" } }) : route.continue(),
  );
  await page.goto("/review");
  const alert = page.locator("p[role=alert]");
  await expect(alert).toBeVisible();
  await page.waitForTimeout(1500); // 最初の読み込みが、すべて失敗するまで待つ
  await expect(page.getByRole("heading", { name: "確定した買い目の結果" })).toHaveCount(0);
  broken = false; // 画面を開き直さなくても、読み直して直る
  await expect(page.getByRole("heading", { name: "確定した買い目の結果" })).toBeVisible({ timeout: 15000 });
  await expect(alert).toHaveCount(0);
  const races = page.locator("section", { has: page.getByRole("heading", { name: "レース別" }) });
  await expect(races.locator("tbody tr td:first-child").first()).toHaveText(/^京都9R /);
});

test("YouTube の画面は、今の設定の公開範囲を説明に出す", async ({ page }) => {
  // 本物の設定に触れないよう、架空の返事に差し替える
  const settings = {
    ...{ channel_id: "", title_template: "{title}", tags: [], privacy: "public", category: "17" },
    ...{ playlist_prediction: "", playlist_results: "", playlists: [] },
  };
  const status = { configured: true, connected: false, matches: false, channel: null, redirect_uri: "" };
  await page.route("**/api/youtube", (route) => route.fulfill({ json: { ...status, settings } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/youtube");
  await expect(page.getByText("今の既定は「公開」です")).toBeVisible();
  await expect(page.getByText("既定は「非公開」です")).toHaveCount(0);
  // スマホの幅でも、入力欄が画面の外に出ない
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0);
});

test("メニューは今いる画面を示し、止まった処理の件数を出す", async ({ page }) => {
  await page.route("**/api/jobs/summary", (route) => route.fulfill({ json: { active: 12, stopped: 3 } }));
  await page.goto("/");
  const menu = page.getByRole("navigation", { name: "メニュー" });
  const current = menu.locator('[aria-current="page"]');
  await expect(current).toHaveText("レース一覧");
  await expect(menu.getByRole("link", { name: "処理の状況（動作中12、停止3）" })).toBeVisible();
  await menu.getByRole("link", { name: "AIアカウント" }).click();
  await expect(page.getByRole("heading", { name: "AIアカウント" })).toBeVisible();
  await expect(current).toHaveText("AIアカウント");
  // スマホでも、今いる画面の項目が見える。スクロールしても、項目の段は上に残る
  await page.setViewportSize({ width: 390, height: 300 });
  await page.reload();
  expect((await page.locator("header").boundingBox())!.height).toBeLessThan(100);
  await expect(current).toBeInViewport({ ratio: 1 });
  await page.mouse.wheel(0, 200);
  await expect(current).toBeInViewport({ ratio: 1 });
});

test("選んだものはURLに残り、読み直しと「戻る」で同じものが開く", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  // 1日の予想
  await page.goto("/day");
  await page.getByRole("button", { name: /大穴狙い Claude$/ }).click();
  await expect(page).toHaveURL(/\/day\?plan=\d+$/);
  const bets = page.getByRole("heading", { name: /日の買い目/ });
  await expect(bets).toBeVisible();
  const title = await bets.textContent();
  await page.reload();
  await expect(bets).toHaveText(title!);
  await page.getByRole("heading", { name: "これまでの予想" }).click(); // 予想を開いている間は、閉じてある
  await page.getByLabel("過去予想").selectOption({ index: 1 });
  await expect(bets).not.toHaveText(title!);
  await page.goBack();
  await expect(bets).toHaveText(title!);
  // レース一覧。詳細から戻っても、同じ競馬場が開く
  await page.goto("/");
  await page.getByRole("button", { name: /^東京/ }).click();
  await page.locator("td a").first().click();
  await page.getByRole("link", { name: "← 東京のレース一覧へ戻る" }).click();
  await expect(page.getByRole("button", { name: /東京/ })).toHaveAttribute("aria-pressed", "true");
  // 答え合わせの全期間
  await page.goto("/review");
  await page.getByRole("button", { name: "全期間を見る" }).click();
  await expect(page).toHaveURL(/date=all$/);
  await page.reload();
  await expect(page.getByLabel("日付（空なら全期間）")).toHaveValue("");
  await expect(page.getByRole("heading", { name: "確定した買い目の結果" })).toBeVisible();
});

test("見るものが上、入力するものが下に並ぶ", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  const top = async (name: string | RegExp) =>
    (await page.getByRole("heading", { name, exact: true }).first().boundingBox())!.y;
  await page.goto("/");
  await expect(page.locator("td a").first()).toBeVisible();
  expect(await top("レース")).toBeLessThan(await top("JRAから集める"));

  // レースの詳細：印と買い目 → 評価表 → 入力。根拠は押すと開く。前後のレースへ移れる
  await page.locator("td a").first().click();
  await expect(page.getByRole("heading", { name: "印と買い目" })).toBeVisible();
  expect(await top("印と買い目")).toBeLessThan(await top("評価表（確定済み）"));
  expect(await top("評価表（確定済み）")).toBeLessThan(await top("もう一度予想する"));
  const reason = page.getByText("架空の根拠");
  await expect(reason).toHaveCount(0);
  await page
    .getByRole("button", { name: /の根拠$/ })
    .first()
    .click();
  await expect(reason).toHaveCount(1);
  await page.getByRole("button", { name: "根拠を全部開く" }).click();
  await expect(reason).toHaveCount(12);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("9R");
  await page.getByRole("link", { name: "次のレース（10R）" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("10R");
  await page.getByRole("button", { name: "Gemini" }).click();
  await expect(page.getByRole("button", { name: "✓ Gemini" })).toBeVisible();

  // 1日の予想：開くと条件が閉じ、買い目が画面の中に出る。見送りは理由ごとにまとまる
  await page.goto("/day");
  await expect(page.getByLabel("予算（円）", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /大穴狙い Claude$/ }).click();
  await expect(page.getByRole("heading", { name: /日の買い目/ })).toBeInViewport();
  await expect(page.getByLabel("予算（円）", { exact: true })).toBeHidden();
  // 買うのは、10万円以上になる見込みの高いレースから。見込みと予想配当を出す（ADR 0029）
  await expect(page.getByRole("columnheader", { name: "10万円以上の見込み" })).toBeVisible();
  await expect(page.getByText(/^予想配当：1[5-9]\d,\d{3}円〜/).first()).toBeVisible();
  await page.getByRole("button", { name: /^見送り/ }).click();
  await expect(page.getByText(/も全部買うには、予算があと[\d,]+円必要です/)).toBeVisible();
  await page.getByText("条件", { exact: true }).click();
  await expect(page.getByLabel("予算（円）", { exact: true })).toHaveValue("5000");
});

test("トップに、開催日の進み具合と、次に押すボタンを1つ出す", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  // デモは、明日の予想が終わって、まだ確定していないところ
  await page.goto("/");
  const section = page.locator("section", { has: page.getByRole("heading", { name: /の進み具合$/ }) });
  await expect(section.getByRole("heading")).toContainText("次の開催日");
  await expect(section.getByRole("listitem")).toHaveCount(6);
  await expect(section.getByRole("listitem").filter({ hasText: "次にすること" })).toContainText("確定");
  await section.getByRole("link", { name: "買い目を確かめる" }).click();
  await expect(page.getByRole("heading", { name: /日の買い目/ })).toBeVisible();

  // 結果を集めるときだけ、その場で頼む。本物のJRAに接続しないよう、返事を差し替える
  const steps = [{ label: "結果", state: "次にすること", detail: "0/36レース" }];
  const day = { date: "2099-12-06", when: "今日", plan_id: 1, steps, message: "", last_start: "16:25" };
  let next = "results";
  const sent: unknown[] = [];
  await page.route("**/api/days/progress", (route) => route.fulfill({ json: { ...day, next } }));
  await page.route("**/api/days/results", (route) => {
    sent.push(route.request().postDataJSON());
    next = "working";
    return route.fulfill({ json: { job: 1 } });
  });
  await page.goto("/");
  await section.getByRole("button", { name: "結果を集める" }).click();
  await expect(section.getByText("処理が動いています")).toBeVisible();
  await expect(section.getByRole("button")).toHaveCount(0);
  expect(sent).toEqual([{ date: "2099-12-06" }]);

  // 予想を始めるときは、その日を選んだ条件の画面を開くだけ
  next = "predict";
  await page.goto("/");
  await section.getByRole("link", { name: "1日の予想を開く" }).click();
  await expect(page).toHaveURL(/\/day\?date=2099-12-06$/);
  await expect(page.getByRole("textbox", { name: "日付" })).toHaveValue("2099-12-06");
});

test("答え合わせはタブで分かれ、収支の推移を日ごとに読める", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  const day = (date: string, profit: number, cumulative: number) => ({
    ...{ date, profit, cumulative, stake: 1000, refund: 0, payout: profit + 1000, waiting: 0 },
  });
  await page.route("**/api/review/trend", (route) =>
    route.fulfill({
      json: {
        locked: [
          day("2099-12-05", -1000, -1000),
          day("2099-12-06", 4000, 3000),
          day("2099-12-12", -500, 2500),
        ],
        actual: [],
        proposed: [day("2099-12-05", 200, 200)],
      },
    }),
  );
  await page.goto("/review");
  const section = page.locator("section", { has: page.getByRole("heading", { name: /^収支の推移/ }) });
  const readout = section.locator(".readout");
  // 選ぶまでは、最後の日。矢印キーで前の日に動く
  await expect(readout).toContainText("2099年12月12日まで +2,500円");
  await section.getByRole("img").focus();
  await page.keyboard.press("ArrowLeft");
  await expect(readout).toContainText("2099年12月6日まで +3,000円");
  await expect(readout).toContainText("この日 +4,000円");
  // なぞると、いちばん近い日になる
  await section.getByRole("img").hover({ position: { x: 90, y: 100 } });
  await expect(readout).toContainText("2099年12月5日まで -1,000円");
  await section.getByText("日ごとの数字を見る（3日分）").click();
  await expect(section.locator("tbody tr").first()).toContainText("2099年12月12日");
  await section.getByRole("button", { name: "実際に買った分" }).click();
  await expect(section.getByText("まだ結果がありません")).toBeVisible();
  await section.getByRole("button", { name: /^提案どおり/ }).click();
  await expect(section.getByText("まだ1日分なので")).toBeVisible();

  // 開いたタブはURLに残り、読み直しても、日付を変えても同じタブのまま
  await page.getByRole("tab", { name: "プロンプトを直す" }).click();
  await expect(section).toBeHidden();
  await page.reload();
  await expect(page.getByRole("tab", { name: /プロンプトを直す/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "全期間を見る" }).click();
  await expect(page).toHaveURL(/tab=revise&date=all$/);
});

test("答え合わせに、年ごとの収支が出る", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  const year = { until: "2099-12-06", days: 3, stake: 30000, refund: 0, payout: 18200, profit: -11800 };
  let years: object[] = [];
  await page.route("**/api/review/yearly", (route) => route.fulfill({ json: { start: 2027, years } }));
  await page.goto("/review");
  const section = page.locator("section", { has: page.getByRole("heading", { name: "年の収支" }) });
  await expect(section).toContainText("2027年の開催日から数えます。まだ結果がありません。");
  years = [
    { ...year, year: 2099, roi: 60.7, waiting: 2 },
    { ...year, year: 2098, until: "2098-12-28", payout: 31000, profit: 1000, roi: 103.3, waiting: 0 },
  ];
  await page.reload();
  const rows = section.locator("tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("2099年12月6日まで（3開催日）");
  await expect(rows.first()).toContainText("-11,800円");
  await expect(rows.first()).toContainText("2件");
  await expect(rows.last()).toContainText("+1,000円");
});

test("動画の設定で、読み方・素材・レイアウトを決められる", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "本番の設定を変えないよう、デモだけで動かす");
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/video");
  await page.getByRole("link", { name: "動画の設定（読み方・声とBGM・素材・レイアウト）" }).click();
  await expect(page.getByRole("heading", { name: "動画の設定", level: 1 })).toBeVisible();

  const word = `架空${Date.now()}`;
  await page.getByLabel("言葉", { exact: true }).fill(word);
  await page.getByLabel("読み方（ひらがなかカタカナ）").fill("かくう");
  await page.getByLabel("アクセント").selectOption({ label: "カク↘ウ" });
  await page.getByRole("button", { name: "登録する", exact: true }).click();
  await expect(page.getByRole("row", { name: word })).toContainText("カク↘ウ");
  await page.getByRole("button", { name: `「${word}」を直す` }).click();
  await expect(page.getByLabel("アクセント")).toHaveValue("2");
  // 入力欄が、上に固定したメニューの裏に隠れない
  const top = (await page.getByLabel("読み方（ひらがなかカタカナ）").boundingBox())!.y;
  const menu = (await page.getByRole("banner").boundingBox())!;
  expect(top).toBeGreaterThan(menu.y + menu.height);
  await page.getByLabel("アクセント").selectOption({ label: "カ↘クウ" });
  await page.getByRole("button", { name: "直した内容で保存する" }).click();
  await expect(page.getByRole("row", { name: word })).toContainText("カ↘クウ");
  await page.getByRole("button", { name: `「${word}」を消す` }).click();
  await expect(page.getByRole("row", { name: word })).toHaveCount(0);

  // 1×1 の PNG を背景にする
  await page.getByRole("tab", { name: "素材" }).click();
  const png =
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";
  await page.getByLabel("背景の画像を取り込む").setInputFiles({
    ...{ name: "a.png", mimeType: "image/png" },
    buffer: Buffer.from(png, "base64"),
  });
  await expect(page.getByRole("img", { name: "背景の画像" })).toBeVisible();
  await page.getByRole("button", { name: "取り込んだ背景の画像を外す" }).click();
  await expect(page.getByRole("img", { name: "背景の画像" })).toHaveCount(0);

  await page.getByRole("tab", { name: "レイアウト" }).click();
  await expect(page).toHaveURL(/tab=layouts/);
  await expect(page.getByRole("img", { name: "レイアウトの見本" })).toBeVisible();
  await page.getByLabel("見出しの帯").fill("#ffff00"); // 白い文字が読めない色は残せない
  await expect(page.getByText("白い文字が読みにくい色です")).toBeVisible();
  await page.getByLabel("見出しの帯").fill("#123456");
  await expect(page.getByText("白い文字が読みにくい色です")).toHaveCount(0);
  await page.getByLabel("名前（30文字まで）").fill(word);
  await page.getByRole("button", { name: "新しいレイアウトとして残す" }).click();
  await page.getByRole("button", { name: `「${word}」を使う` }).click();
  await expect(page.getByRole("row", { name: word })).toContainText("使用中");
  await page.getByRole("button", { name: `「${word}」を消す` }).click();
  await expect(page.getByRole("row", { name: "標準" })).toContainText("使用中");
});

test("動画の設定で、声とBGMを決め、標準に戻せる", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "本番の設定を変えないよう、デモだけで動かす");
  page.on("dialog", (dialog) => void dialog.accept());
  const asked: { settings: { gap_ms: number } }[] = [];
  await page.route("**/api/video-sound/preview", (route) => {
    asked.push(route.request().postDataJSON() as (typeof asked)[number]);
    return route.fulfill({ status: 409, json: { detail: "架空の理由" } });
  });
  await page.goto("/video/settings?tab=sound");
  const speed = page.getByRole("group", { name: "四国めたん" }).getByLabel("速さ");
  await expect(speed).toHaveValue("100");
  const save = page.getByRole("button", { name: "保存する", exact: true });
  await expect(save).toBeDisabled(); // 変えていなければ押せない
  await speed.fill("120");
  await page.getByLabel("セリフの後の間").fill("500");
  await page.getByLabel("BGMの大きさ").fill("0");
  await expect(page.getByText("流さない", { exact: false }).first()).toBeVisible();
  await page.getByRole("button", { name: "この値で聞く" }).click(); // 保存する前の値で聞く
  await expect(page.getByText("架空の理由")).toBeVisible();
  expect(asked[0].settings.gap_ms).toBe(500);
  await expect(speed).toHaveValue("120"); // 聞いても、変更は残る

  await save.click();
  await expect(page.getByText("この画面で決めた値")).toBeVisible();
  await page.reload();
  await expect(speed).toHaveValue("120");
  await page.getByRole("button", { name: "標準に戻す" }).click();
  await expect(speed).toHaveValue("100");
  await expect(page.getByText("標準の値")).toBeVisible();
});

test("読み方の候補から、今の読みを調べ、読み方を付ける言葉を選ぶ", async ({ page }) => {
  // 登録してある読み方に触れないよう、架空の返事に差し替える
  const words = Array.from({ length: 21 }, (_, i) => ({
    ...{ word: `架空${"甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌"[i]}`, count: 30 - i },
    example: `架空のセリフ${i + 1}なのだ`,
  }));
  const asked: string[][] = [];
  await page.route("**/api/video-readings/candidates", (route) =>
    route.fulfill({ json: { videos: 3, words } }),
  );
  await page.route("**/api/video-readings/guess", (route) => {
    const body = route.request().postDataJSON() as { words: string[] };
    asked.push(body.words);
    return route.fulfill({ json: Object.fromEntries(body.words.map((w) => [w, "カクウ"])) });
  });
  await page.goto("/video/settings");
  await expect(page.getByRole("heading", { name: "読み方の候補（21件）" })).toBeVisible();
  const first = page.getByRole("row", { name: "架空のセリフ1なのだ" });
  await expect(first).toContainText("—");
  await page.getByRole("button", { name: "今の読みを調べる" }).click();
  await expect(first).toContainText("カクウ");
  expect(asked.map((x) => x.length)).toEqual([20]); // 見えている分だけ調べる

  await page.getByRole("button", { name: "「架空甲」に読み方を付ける" }).click();
  await expect(page.getByLabel("言葉", { exact: true })).toHaveValue("架空甲");
  await expect(page.getByLabel("読み方（ひらがなかカタカナ）")).toHaveValue("カクウ");
  await expect(page.getByLabel("読み方（ひらがなかカタカナ）")).toBeFocused();

  // 登録する前に、選んだアクセントで聞ける
  const drafts: unknown[] = [];
  await page.route("**/api/video-readings/speak", (route) => {
    drafts.push((route.request().postDataJSON() as { draft: unknown }).draft);
    return route.fulfill({ status: 409, json: { detail: "架空の理由" } });
  });
  await page.getByLabel("アクセント").selectOption({ label: "カ↘クウ" });
  await page.getByRole("button", { name: "登録する前に聞く" }).click();
  await expect(page.getByText("架空の理由")).toBeVisible();
  expect(drafts).toEqual([{ word: "架空甲", reading: "カクウ", accent: 1 }]);

  await page.getByRole("button", { name: "「架空甲」は正しく読めている" }).click();
  await expect(page.getByRole("heading", { name: "読み方の候補（20件）" })).toBeVisible();
  await page.reload(); // 読み直しても残る
  await expect(page.getByRole("heading", { name: "読み方の候補（20件）" })).toBeVisible();
  await page.getByText("正しく読めているとした言葉（1件").click();
  await page.getByRole("button", { name: "「架空甲」を候補に戻す" }).click();
  await expect(page.getByRole("heading", { name: "読み方の候補（21件）" })).toBeVisible();
});

test("台本を画面で直し、検査の答えを見て、動画を作り直す", async ({ page }) => {
  // 本物の動画に触れないよう、架空の返事に差し替える
  const line = (speaker: string, text: string) => ({ speaker, text });
  const script = {
    title: "架空の題名なのだ",
    scenes: {
      opening: [line("ずんだもん", "はじめるのだ"), line("四国めたん", "どうぞ")],
      closing: [line("四国めたん", "おしまい")],
    },
  };
  const view = {
    ...{ id: 2, version: "v1", script, original: null as typeof script | null, pending: false, busy: false },
    ...{ made: true, gap_ms: 100 },
    scenes: [
      { id: "opening", heading: "架空のはじめ", table: ["買うレース：1レース"] },
      { id: "closing", heading: "まとめ", table: ["架空の注意書き"] },
    ],
    limits: { lines: 8, chars: 80, title: 60 },
  };
  const sent: { render: boolean; version: string; scenes: { id: string; lines: unknown[] }[] }[] = [];
  await page.route("**/api/videos/2/script", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: view });
    const body = route.request().postDataJSON();
    sent.push(body);
    if (sent.length === 1)
      return route.fulfill({ status: 422, json: { detail: "架空のはじめ：材料にない数字があります（99）" } });
    const scenes = Object.fromEntries(
      body.scenes.map((s: { id: string; lines: unknown[] }) => [s.id, s.lines]),
    );
    const next = { title: body.title, scenes };
    return route.fulfill({
      json: { ...view, version: "v2", script: next, original: script, pending: true, busy: body.render },
    });
  });
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/video/2/script");
  const save = page.getByRole("button", { name: "保存して動画を作り直す" });
  await expect(save).toBeDisabled(); // 変えるまで押せない
  const first = page.getByLabel("架空のはじめの1つ目のセリフ");
  await first.fill("99番なのだ");
  await save.click();
  // 検査に落ちても、書いた文は消えない
  await expect(page.getByText("材料にない数字があります（99）")).toBeVisible();
  await expect(first).toHaveValue("99番なのだ");

  await first.fill("やるのだ");
  await page.getByRole("button", { name: "架空のはじめの2つ目の後に足す" }).click();
  await page.getByLabel("架空のはじめの3つ目のセリフ").fill("足したのだ");
  await page.getByRole("button", { name: "架空のはじめの3つ目を上へ" }).click();
  await page.getByRole("button", { name: "保存だけする" }).click();
  await expect(page.getByText("保存しました。", { exact: true })).toBeVisible();
  expect(sent[1].render).toBe(false);
  expect(sent[1].scenes[0].lines).toEqual([
    line("ずんだもん", "やるのだ"),
    line("ずんだもん", "足したのだ"),
    line("四国めたん", "どうぞ"),
  ]);

  await page.getByRole("button", { name: "AIが書いた台本に戻す" }).click();
  await expect(first).toHaveValue("はじめるのだ");
  await save.click();
  await expect(page.getByText("動画を作っています。終わるまで直せません。")).toBeVisible();
  expect(sent[2]).toMatchObject({ render: true, version: "v2" });
});

test("動画を作る前に、絵と声を試し見してから作る", async ({ page }) => {
  // 本物の動画に触れないよう、架空の返事に差し替える
  const line = (speaker: string, text: string) => ({ speaker, text });
  const script = {
    title: "架空の題名なのだ",
    scenes: {
      opening: [line("ずんだもん", "はじめるのだ"), line("四国めたん", "どうぞ")],
      closing: [line("四国めたん", "おしまい")],
    },
  };
  const view = {
    ...{
      id: 3,
      version: "v1",
      script,
      original: null,
      pending: false,
      busy: false,
      made: false,
      gap_ms: 100,
    },
    scenes: [
      { id: "opening", heading: "架空のはじめ", table: [] },
      { id: "closing", heading: "まとめ", table: [] },
    ],
    limits: { lines: 8, chars: 80, title: 60 },
  };
  const frames: { scene: string; text: string }[] = [];
  let voice = false; // VOICEVOX が動いているか
  // 0.1秒の無音
  const wav = Buffer.alloc(44 + 1600);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(36 + 1600, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(8000, 24);
  wav.writeUInt32LE(16000, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(1600, 40);
  const sent: { render: boolean }[] = [];
  await page.route("**/api/videos/3/script", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: view });
    sent.push(route.request().postDataJSON() as { render: boolean });
    return route.fulfill({ json: { ...view, busy: true } });
  });
  await page.route("**/api/videos/3/frame", (route) => {
    frames.push(route.request().postDataJSON() as (typeof frames)[number]);
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"/>';
    return route.fulfill({ contentType: "image/svg+xml", body: svg });
  });
  await page.route("**/api/video-readings/speak", (route) =>
    voice
      ? route.fulfill({ contentType: "audio/wav", body: wav })
      : route.fulfill({ status: 409, json: { detail: "VOICEVOX を起動してください" } }),
  );
  await page.goto("/video/3/script");
  await page.getByLabel("架空のはじめの1つ目のセリフ").fill("直したのだ");
  await page.getByRole("button", { name: "はじめから試し見する" }).click();
  const preview = page.getByRole("dialog", { name: "試し見" });
  await expect(preview.getByRole("img", { name: "ずんだもん：直したのだ" })).toBeVisible(); // 保存していない文
  // 声が出せなくても、絵は送って見られる
  await preview.getByRole("button", { name: "声つきで再生" }).click();
  await expect(preview.getByText("VOICEVOX を起動してください")).toBeVisible();
  await preview.getByRole("button", { name: "次のセリフ" }).click();
  await expect(preview.getByRole("img", { name: "四国めたん：どうぞ" })).toBeVisible();
  // 声があれば、最後まで続けて進んで止まる
  voice = true;
  await preview.getByRole("button", { name: "声つきで再生" }).click();
  await expect(preview.getByRole("heading", { name: "まとめ" })).toBeVisible();
  await expect(preview.getByRole("button", { name: "声つきで再生" })).toBeVisible();
  await expect(preview.getByText("3／3")).toBeVisible();
  expect(frames.map((x) => x.text)).toEqual(["直したのだ", "どうぞ", "おしまい"]); // 同じ絵は作り直さない
  await preview.getByRole("button", { name: "閉じる" }).click();
  await expect(preview).toHaveCount(0);

  await page.getByRole("button", { name: "「まとめ」から試し見する" }).click();
  await expect(preview.getByRole("img", { name: "四国めたん：おしまい" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(preview).toHaveCount(0);
  await page.getByLabel("架空のはじめの1つ目のセリフ").fill("はじめるのだ");
  await page.getByRole("button", { name: "この台本で動画を作る" }).click(); // 変えていなくても作れる
  await expect(page.getByText("動画を作っています。終わるまで直せません。")).toBeVisible();
  expect(sent[0].render).toBe(true);
});

test("出馬表とレース結果を、年・月・開催日・会場などで探して開く", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  const finished = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000);
  const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo" }).format(finished);
  const menu = page.getByRole("navigation", { name: "メニュー" });
  await page.goto("/");

  await menu.getByRole("link", { name: "出馬表" }).click();
  await expect(page.getByRole("heading", { name: "見つかったレース（12件）" })).toBeVisible();
  // 出馬表では、レースと配当の欄を出さない
  await expect(page.getByLabel("レース", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("3連単の配当（円以上）")).toHaveCount(0);
  await page.getByLabel("年", { exact: true }).selectOption(day.slice(0, 4));
  await page.getByLabel("月", { exact: true }).selectOption(String(Number(day.slice(5, 7))));
  await page.getByLabel("開催日").selectOption(day);
  await expect(page.getByRole("heading", { name: "見つかったレース（6件）" })).toBeVisible();
  await page.getByRole("button", { name: "10R 架空特別" }).first().click();
  await expect(page.getByRole("columnheader", { name: "前走", exact: true })).toBeVisible();
  // 採点の前にも見る画面なので、人気とオッズは出さない
  await expect(page.locator("main")).not.toContainText(/人気|オッズ/);
  await page.goBack(); // 「戻る」で、条件を残したまま一覧に戻る
  await expect(page.getByRole("heading", { name: "見つかったレース（6件）" })).toBeVisible();
  await page.getByLabel("会場").selectOption("東京");
  await expect(page.getByRole("heading", { name: "見つかったレース（3件）" })).toBeVisible();
  await page.getByRole("button", { name: "11R 架空ステークス" }).click();
  await expect(page.getByRole("heading", { name: /東京11R 架空ステークス/ })).toBeVisible();

  await page.getByRole("link", { name: "レース結果を見る" }).click();
  await expect(page.getByRole("heading", { name: "払戻（100円あたり）" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "1着", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "← 検索の一覧へ戻る" }).click();
  await expect(page.getByRole("heading", { name: "見つかったレース（6件）" })).toBeVisible();
  await page.getByLabel("会場").selectOption("京都");
  await expect(page.getByRole("heading", { name: "見つかったレース（3件）" })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("会場")).toHaveValue("京都");
  // 年と月を選ばなくても、開催日・会場・レースで決まれば開く
  await page.getByRole("button", { name: "条件を消す" }).click();
  await page.getByLabel("開催日").selectOption(day);
  await page.getByLabel("会場").selectOption("京都");
  await page.getByLabel("レース", { exact: true }).selectOption("11");
  await expect(page.getByLabel("年", { exact: true })).toHaveValue("");
  await expect(page.getByRole("heading", { name: /京都11R 架空ステークス/ })).toBeVisible();
});

test("レース結果を、3連単の配当の金額以上で探す", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  await page.goto("/results");
  const amounts = async () =>
    (await page.locator("tbody tr td:last-child").allInnerTexts()).map((x) => Number(x.replace(/\D/g, "")));
  await expect(page.locator("tbody tr")).toHaveCount(6);
  const all = (await amounts()).sort((a, b) => a - b);
  const floor = all[3]; // ちょうどの金額も入る
  const expected = all.filter((x) => x >= floor);
  const input = page.getByLabel("3連単の配当（円以上）");
  await input.fill(floor.toLocaleString("ja-JP")); // カンマつきでも読む
  await input.press("Enter");
  await expect(page.locator("tbody tr")).toHaveCount(expected.length);
  expect((await amounts()).sort((a, b) => a - b)).toEqual(expected);
  await page.reload();
  await expect(input).toHaveValue(String(floor));
  await input.fill("たくさん");
  await page.getByRole("button", { name: "探す" }).click();
  await expect(page.getByText("数字で入れてください")).toBeVisible();
  await input.fill("900000000");
  await input.press("Enter");
  await expect(page.getByText("条件に合うレースはありません。")).toBeVisible();
  await page.getByRole("button", { name: "条件を消す" }).click();
  await expect(input).toHaveValue("");
  await expect(page.locator("tbody tr")).toHaveCount(6);
  // 読めない金額を打ちかけていても、「条件を消す」で空になる
  await page.getByLabel("会場").selectOption("京都");
  await input.fill("たくさん");
  await page.getByRole("button", { name: "条件を消す" }).click();
  await expect(input).toHaveValue("");
});

test("AIの接続を解除し、つなぎ直せる", async ({ page }) => {
  // 本物の接続を変えないよう、返事を差し替える
  let connected = true;
  const sent: unknown[] = [];
  await page.route("**/api/health", (route) =>
    route.fulfill({
      json: {
        ai: {
          ...{ alive: true, paid_key: false, max_usd: 1 },
          providers: [
            {
              ...{ id: "claude", name: "Claude", paused: false },
              connected,
              problem: connected ? "" : "接続を解除しています。「AIアカウント」の画面で接続すると使えます",
            },
            { id: "chatgpt", name: "ChatGPT", problem: "休止中", paused: true, connected: true },
          ],
        },
      },
    }),
  );
  await page.route("**/api/ai/providers/claude/connection", (route) => {
    const body = route.request().postDataJSON() as { connected: boolean };
    sent.push(body);
    connected = body.connected;
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto("/ai");
  const row = page.getByRole("row", { name: /Claude/ });
  const off = row.getByRole("button", { name: "接続を解除" });
  await expect(page.getByRole("row", { name: /ChatGPT/ }).getByRole("button")).toHaveCount(0);
  page.once("dialog", (dialog) => dialog.dismiss()); // やめたら、何もしない
  await off.click();
  expect(sent).toEqual([]);
  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("Mac のログインは残ります");
    return dialog.accept();
  });
  await off.click();
  await expect(row).toContainText("解除中");
  await expect(row.getByRole("button", { name: "ブラウザでログイン" })).toHaveCount(0);
  await row.getByRole("button", { name: "接続する" }).click();
  await expect(row).toContainText("使えます");
  expect(sent).toEqual([{ connected: false }, { connected: true }]);
});

test("確定した買い目に、取得したオッズと払戻の目安が出る", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  await page.goto("/day");
  await page.getByLabel("過去予想").selectOption({ index: 1 });
  await expect(page.getByText(/当たったときの払戻の目安：[\d,]+円/).first()).toBeVisible();
  await page.getByText("個別の買い目とオッズ").first().click();
  await expect(page.getByText(/→\d+（[\d,.]+倍）/).first()).toBeVisible();
  // 取得は、押したときだけ頼む。デモでは本物の仕事を作らない
  let asked = 0;
  await page.route("**/api/plans/*/odds", (route) => {
    asked += 1;
    return route.fulfill({ json: { job: 1 } });
  });
  await page.getByRole("button", { name: "買い目のオッズを取得" }).click();
  await expect.poll(() => asked).toBe(1);
});

test("買い目をレースごとに大きく見て、入力した印をこのブラウザに残す", async ({ page, baseURL }) => {
  test.skip(!baseURL?.includes("8090"), "デモだけで確かめる");
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() !== "GET") writes.push(request.url());
  });
  await page.goto("/day");
  await page.getByLabel("過去予想").selectOption({ index: 1 });
  await page
    .getByRole("link", { name: /買い目を大きく見る（入力済み 0\// })
    .first()
    .click();
  await expect(page).toHaveURL(/\/day\/\d+\/\d+$/);
  const boxes = page.getByRole("checkbox");
  await expect(boxes.first()).not.toBeChecked();
  const count = await boxes.count();
  await expect(page.getByText(`${count}件中 0件`)).toBeVisible();
  await boxes.first().check();
  await expect(page.getByText(`${count}件中 1件`)).toBeVisible();
  // 読み直しても、一覧へ戻っても残る
  await page.reload();
  await expect(boxes.first()).toBeChecked();
  await page.getByRole("link", { name: "← 1日の予想へ戻る" }).click();
  await expect(page.getByRole("link", { name: `入力済み 1/${count}` })).toBeVisible();
  await page.goBack();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "チェックを全部外す" }).click();
  await expect(page.getByText(`${count}件中 0件`)).toBeVisible();
  expect(writes).toEqual([]); // 印は送らない
});

test("馬場が仮のままなら知らせ、確認してから取り直す", async ({ page }) => {
  const config = {
    ...{ budget: 5000, spent: 0, provider: "claude", model: null, style: "大穴狙い" },
    ...{ types: ["3連単"], rescore: false },
  };
  const track = { venue: "中京", surface: "芝", going: "良", assumed: true, weather: "", races: 5 };
  const plan = {
    ...{ id: 1, date: "2099-12-06", config, stage: "完了", message: "予想が終わりました", locked: false },
    ...{ missing: [], settlement: null, ticket_odds: null },
    bets: { items: [], win5: null, unit: 100, total: 0, left: 5000 },
    going: {
      tracks: [track, { ...track, surface: "ダート", going: "重", assumed: false, weather: "雨", races: 7 }],
      ...{ stale: 7, job: { status: "失敗", progress: "", error: "架空の理由" } },
    },
  };
  let pressed = 0;
  await page.route("**/api/plans", (route) => route.fulfill({ json: [plan] }));
  await page.route("**/api/plans/1", (route) => route.fulfill({ json: plan }));
  await page.route("**/api/plans/1/going", (route) => {
    pressed += 1;
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto("/day?plan=1");
  await expect(page.getByText("馬場：中京 芝：良（仮）、中京 ダート：重（雨）")).toBeVisible();
  await expect(page.getByText("5レースの馬場は、仮に「良」としています。")).toBeVisible();
  await expect(page.getByText("7レースは、今と違う馬場で採点しています。")).toBeVisible();
  await expect(page.getByText("馬場の取り直し：架空の理由")).toBeVisible();
  const button = page.getByRole("button", { name: "馬場とオッズを取り直す" });
  page.once("dialog", (dialog) => void dialog.dismiss());
  await button.click();
  expect(pressed).toBe(0); // 断ったら、何も頼まない
  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("最大で12レース");
    void dialog.accept();
  });
  await button.click();
  await expect.poll(() => pressed).toBe(1);
});
