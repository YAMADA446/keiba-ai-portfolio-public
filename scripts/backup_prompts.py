#!/usr/bin/env python3
"""予想・レース選び・動画の台本のプロンプトの、DBにある全版の控えを取る（ADR 0009・0016・0018）。正本はDBなので、DBが壊れたときのために使う。

    python3 scripts/backup_prompts.py              # → .local/backup/prompts/YYYYMMDD-HHMM/
    python3 scripts/backup_prompts.py --out 置き場所

動いているアプリのAPIから読むだけで、DBには何も書かない。標準ライブラリだけを使う。
"""

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
OTHER_KINDS = ("レース選び", "動画")


def get(base: str, path: str) -> bytes:
    with urllib.request.urlopen(base + path, timeout=30) as r:
        return r.read()


def safe(name: str) -> str:
    """ファイル名に使えない文字を「_」にする（「過去版/Ver.1.4.md」なども1つの名前にする）。"""
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_") or "prompt"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    parser.add_argument("--out", type=Path, default=ROOT / ".local" / "backup" / "prompts" / stamp)
    args = parser.parse_args()

    rows = [r for r in json.loads(get(args.url, "/api/prompts")) if r["id"] is not None]
    known = {r["id"] for r in rows}
    for kind in OTHER_KINDS:
        try:
            others = json.loads(get(args.url, "/api/prompts?kind=" + quote(kind)))
        except urllib.error.HTTPError as error:
            if error.code != 422:
                raise
            continue  # この種類を知らない、前のアプリ
        # 種類を分ける前のアプリ（0012まで）は、どちらでも予想の版を返す
        rows += [r for r in others if r["id"] not in known and r.get("kind") == kind]
    if not rows:
        print("DBにプロンプトの版がありません。控えは作りませんでした")
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    for row in rows:
        row.setdefault("version", row["id"])  # 版の番号より前のDB（0008まで）では id で代える
        text = get(args.url, f"/api/prompts/{row['id']}.md")
        # 書き出した中身が、DBの識別（hash）と同じかを確かめる
        if hashlib.sha256(text).hexdigest()[:12] != row["hash"]:
            print(f"v{row['version']} の中身が識別と合いません。控えを中止します", file=sys.stderr)
            return 1
        # 版の番号は種類ごとなので、予想のほかは種類も付ける
        prefix = f"{row['kind']}_" if row.get("kind") in OTHER_KINDS else ""
        minor = f".{row['minor']}" if row.get("minor") else ""
        row["file"] = f"{prefix}v{row['version']:03d}{minor}_{safe(row['name'])}"
        if not row["file"].endswith(".md"):
            row["file"] += ".md"
        (args.out / row["file"]).write_bytes(text)
    (args.out / "index.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf-8")
    print(f"{len(rows)}版の控えを {args.out} に作りました")
    return 0


if __name__ == "__main__":
    sys.exit(main())
