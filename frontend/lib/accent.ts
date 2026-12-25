/** 1拍のかな。backend/app/video/reading.py の MORA と同じ（VOICEVOX の数え方） */
const MORA =
  /[イキギシジチヂニヒビピミリテデヴ]ェ|[キギシジチヂニヒビピミリテデヴ][ャュョ]|[キギニヒビピミリテデスズ]ィ|[トド]ゥ|[クグ][ァィゥェォヮ]|[ツフヴ][ァィェォ]|ウ[ィゥェォ]|./g;

/** 打っている途中の読み方を、登録されるときと同じカタカナにする */
export function toKatakana(kana: string): string {
  return kana
    .normalize("NFKC")
    .replace(/\s+/g, "")
    .replace(/[ぁ-ゔ]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 0x60));
}

export function moras(kana: string): string[] {
  return toKatakana(kana).match(MORA) ?? [];
}

/** 声が下がる所を「↘」で見せる。例：カクウ↘ザン */
export function accentText(kana: string, accent: number | null): string {
  if (accent === null) return "VOICEVOX に任せる";
  const parts = moras(kana);
  if (accent === 0) return `${parts.join("")}（下がらない）`;
  const text = `${parts.slice(0, accent).join("")}↘${parts.slice(accent).join("")}`;
  return accent === parts.length ? `${text}（次の言葉で下がる）` : text;
}

/** 選べるアクセント。読み方がまだなければ「下がらない」と「任せる」だけ */
export function accentOptions(kana: string): { accent: number | null; text: string }[] {
  const all = [0, ...moras(kana).map((_, i) => i + 1), null];
  return all.map((accent) => ({
    accent,
    text: accent === 0 && !kana.trim() ? "下がらない" : accentText(kana, accent),
  }));
}
