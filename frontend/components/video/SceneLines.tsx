"use client";

import { added, moved } from "@/lib/script";
import type { ScriptLine, VideoScriptView } from "@/lib/types";

interface Props {
  heading: string;
  lines: ScriptLine[];
  limits: VideoScriptView["limits"];
  disabled: boolean;
  onChange: (lines: ScriptLine[]) => void;
  onSpeak: (line: ScriptLine) => void;
}

/** 1つの場面のセリフ。書き直す・話し手を替える・足す・消す・並べ替える */
export function SceneLines({ heading, lines, limits, disabled, onChange, onSpeak }: Props) {
  const set = (i: number, next: Partial<ScriptLine>) =>
    onChange(lines.map((line, n) => (n === i ? { ...line, ...next } : line)));
  return (
    <ol className="lines" aria-label={`${heading}のセリフ`}>
      {lines.map((line, i) => {
        const name = `${heading}の${i + 1}つ目`;
        return (
          <li key={i}>
            <select
              value={line.speaker}
              disabled={disabled}
              aria-label={`${name}の話し手`}
              onChange={(e) => set(i, { speaker: e.target.value })}
            >
              <option>ずんだもん</option>
              <option>四国めたん</option>
            </select>
            <div>
              <textarea
                rows={2}
                value={line.text}
                maxLength={limits.chars}
                disabled={disabled}
                aria-label={`${name}のセリフ`}
                onChange={(e) => set(i, { text: e.target.value })}
              />
              <div className="sub count">
                {line.text.length}／{limits.chars}文字
              </div>
            </div>
            <span className="actions">
              <button
                className="s small"
                disabled={disabled || !line.text.trim()}
                aria-label={`${name}を聞く`}
                onClick={() => onSpeak(line)}
              >
                聞く
              </button>
              <button
                className="s small"
                disabled={disabled || i === 0}
                aria-label={`${name}を上へ`}
                onClick={() => onChange(moved(lines, i, -1))}
              >
                ↑
              </button>
              <button
                className="s small"
                disabled={disabled || i === lines.length - 1}
                aria-label={`${name}を下へ`}
                onClick={() => onChange(moved(lines, i, 1))}
              >
                ↓
              </button>
              <button
                className="s small"
                disabled={disabled || lines.length >= limits.lines}
                aria-label={`${name}の後に足す`}
                onClick={() => onChange(added(lines, i))}
              >
                足す
              </button>
              <button
                className="s small"
                disabled={disabled || lines.length === 1}
                aria-label={`${name}を消す`}
                onClick={() => onChange(lines.filter((_, n) => n !== i))}
              >
                消す
              </button>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
