/** 失敗した返事を、画面に出す文にする */
async function failure(response: Response): Promise<Error> {
  const json = await response.json().catch(() => null);
  const detail = typeof json?.detail === "string" ? json.detail : null;
  return new Error(detail ?? `エラー（${response.status}）。入力を確認してください`);
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const file = body instanceof Blob; // 画像などのファイルは、そのまま送る
  const type = file ? "application/octet-stream" : "application/json";
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": type } : {},
    body: file ? body : body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw await failure(response);
  return (await response.json().catch(() => null)) as T;
}

/** 音声や画像を受け取る（試し聞き、レイアウトの見本） */
export async function apiBlob(path: string, body: unknown, signal?: AbortSignal): Promise<Blob> {
  const response = await fetch(`/api${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw await failure(response);
  return response.blob();
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** 本文を文字のまま受け取る（Markdownの書き出しなど） */
export async function apiText(path: string): Promise<string> {
  const response = await fetch(`/api${path}`);
  if (!response.ok) throw new Error(`読み込めません（${response.status}）`);
  return response.text();
}
