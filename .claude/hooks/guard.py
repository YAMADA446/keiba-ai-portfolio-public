#!/usr/bin/env python3
"""AIが道具を使う前に、危ない操作を止める（PreToolUse）。

終了コード2で操作を止め、理由をAIへ返す。完全な防御ではなく、うっかりを防ぐための柵。
"""

import json
import re
import sys

# .env、AIのログイン情報、個人の記録、YouTube の更新用トークン（入れ物の /data/youtube。ADR 0012）
SECRET_PATH = re.compile(
    r"(^|[/\s'\"=])(\.env(?!\.example)(\.\w+)?|auth\.json)($|[\s'\"|;&)<>])|(^|[/\s'\"])記録/|/data/youtube\b"
)
COMMANDS = (
    (re.compile(r"\bgit\s+push\b.*(--force\b|\s-f\b|--force-with-lease)"), "履歴を上書きするプッシュはしません"),
    (re.compile(r"\bgit\s+(reset\s+--hard|clean\s+-\w*f)"), "作業中の変更が消えるため、利用者に確認してください"),
    (
        re.compile(r"\bdocker\s+compose\b.*\bdown\b.*(\s-v\b|--volumes)"),
        "予想のデータが消えるため、利用者に確認してください",
    ),
    (re.compile(r"\bgh\s+repo\s+(delete|edit\b.*--visibility)"), "公開範囲の変更と削除は、利用者が行います"),
    (re.compile(r"ANTHROPIC_API_KEY\s*=\s*\S+.*\bclaude\b"), "APIキーを使う呼び出しは、画面の確認を通してください"),
)


def reason_to_block(tool: str, data: dict) -> str:
    """止める理由。空なら通す。"""
    if tool == "Bash":
        command = data.get("command", "")
        if SECRET_PATH.search(command):
            return "秘密の値や個人の記録に触れる操作です"
        return next((reason for pattern, reason in COMMANDS if pattern.search(command)), "")
    target = str(data.get("file_path") or data.get("path") or data.get("notebook_path") or "")
    if SECRET_PATH.search(target + " "):
        return "秘密の値や個人の記録に触れる操作です"
    if tool in ("Edit", "Write") and re.search(r"プロンプト/(予想|レース選び)/過去版/", target):
        return "過去の版は書き換えません。新しい版を作ってください"
    return ""


def main() -> int:
    try:
        event = json.load(sys.stdin)
        reason = reason_to_block(event.get("tool_name", ""), event.get("tool_input") or {})
    except (ValueError, AttributeError):
        print("フックへの入力を読めません", file=sys.stderr)
        return 2  # 分からないときは止める
    if reason:
        print(f"{reason}（AGENTS.md）", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
