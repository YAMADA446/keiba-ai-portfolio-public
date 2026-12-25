import { versionLabel } from "@/lib/prompts";
import type { PromptInfo } from "@/lib/types";

/** 今使っている版の名前と識別。使う版がなければ何も出さない */
export function UsingPrompt({ prompts }: { prompts: PromptInfo[] }) {
  const using = prompts.find((prompt) => prompt.active);
  if (!using) return null;
  return (
    <p>
      今使っているもの：
      <b>
        {using.version ? `${versionLabel(using)} ` : ""}
        {using.name}
      </b>
      （識別 {using.hash}）
    </p>
  );
}
