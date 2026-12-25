import type { YoutubePrivacy } from "@/lib/types";

export const PRIVACY_NAMES: Record<YoutubePrivacy, string> = {
  private: "非公開",
  unlisted: "限定公開",
  public: "公開",
};

export const PRIVACIES = Object.keys(PRIVACY_NAMES) as YoutubePrivacy[];

/** 今の既定の公開範囲と、上げた後にどうなるか */
export const privacyNote = (privacy: YoutubePrivacy) =>
  `今の既定は「${PRIVACY_NAMES[privacy]}」です。` +
  (privacy === "private"
    ? "YouTube Studio で確かめてから、公開に切り替えてください。"
    : "上げるとすぐに見られる状態になります。公開範囲は、上げる前に動画ごとに変えられます。");

/** 基本タイトルの見本。サーバーと同じ置き換え（{title} {date} {kind}） */
export const sampleTitle = (template: string) =>
  template
    .replaceAll("{title}", "12月6日の大穴狙いなのだ")
    .replaceAll("{date}", "2026年12月6日")
    .replaceAll("{kind}", "予想");
