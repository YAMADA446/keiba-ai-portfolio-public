export interface StreamEvent {
  text?: string;
  error?: string;
  done?: boolean;
}

/** 途中で切れたデータをつなぎ直し、届いた順に渡す */
export function sseParser(onEvent: (event: StreamEvent) => void) {
  let buffer = "";
  return (chunk: string) => {
    buffer += chunk;
    for (let end = buffer.indexOf("\n\n"); end >= 0; end = buffer.indexOf("\n\n")) {
      const line = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
    }
  };
}

/** POSTした結果を、届いた分から順に受け取る */
export async function streamPost(url: string, onEvent: (event: StreamEvent) => void) {
  const response = await fetch(url, { method: "POST" });
  if (!response.ok || !response.body) {
    const json = await response.json().catch(() => null);
    throw new Error(json?.detail ?? "説明を作れませんでした");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const feed = sseParser(onEvent);
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    feed(decoder.decode(value, { stream: true }));
  }
}
