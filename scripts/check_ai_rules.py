#!/usr/bin/env python3
"""AI用のルールが壊れていないかを調べる。標準ライブラリだけで動く。"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_LINES = 120  # 長すぎる指示は守られにくい
ENTRY_FILES = {"CLAUDE.md": "@AGENTS.md", "GEMINI.md": "@AGENTS.md", ".github/copilot-instructions.md": "AGENTS.md"}
TEST_NAME = re.compile(r"`(test_\w+)`")
LINK = re.compile(r"\]\((?!https?:|#|mailto:)([^)#\s]+)")


def frontmatter(path: Path) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", path.read_text("utf-8"), re.S)
    if not m:
        return {}
    return {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in m[1].splitlines()) if k.strip()}


def check_entries(errors: list[str]) -> None:
    for name, needle in ENTRY_FILES.items():
        path = ROOT / name
        if not path.exists() or needle not in path.read_text("utf-8"):
            errors.append(f"{name}: 正本（AGENTS.md）を指していません")
        elif len(path.read_text("utf-8").splitlines()) > 30:
            errors.append(f"{name}: 長すぎます。共通のルールは AGENTS.md に書いてください")
    if len((ROOT / "AGENTS.md").read_text("utf-8").splitlines()) > MAX_LINES:
        errors.append(f"AGENTS.md: {MAX_LINES}行を超えています")


def check_named(errors: list[str]) -> None:
    files = [(p, p.stem) for p in (ROOT / ".claude/agents").glob("*.md")]
    files += [(p, p.parent.name) for p in (ROOT / ".claude/skills").glob("*/SKILL.md")]
    for path, expected in files:
        meta = frontmatter(path)
        if meta.get("name") != expected:
            errors.append(f"{path.relative_to(ROOT)}: name が {expected} ではありません")
        if len(meta.get("description", "")) < 20:
            errors.append(f"{path.relative_to(ROOT)}: description に、使う場面を書いてください")


def tracked() -> set[Path] | None:
    """Gitに登録されたファイル。Gitが使えなければ None（手元のファイルで調べる）。"""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return {ROOT / name for name in out.decode("utf-8").split("\0") if name}


def check_rule_paths(errors: list[str]) -> None:
    # CIと同じ結果にするため、Gitに登録したファイルだけで当てる（手元だけのファイルでは通さない）
    files = tracked()
    # 「**」は、Python 3.12 までフォルダにしか当たらない。登録したファイルを含むフォルダも数える
    known = None if files is None else files | {d for f in files for d in f.parents}

    def matches(pattern: str) -> bool:
        return any(known is None or p in known for p in ROOT.glob(pattern))

    for path in (ROOT / ".claude/rules").glob("*.md"):
        patterns = re.findall(r'^\s+- "([^"]+)"', path.read_text("utf-8").split("---")[1], re.M)
        if not patterns:
            errors.append(f"{path.relative_to(ROOT)}: paths がありません")
        errors += [f"{path.relative_to(ROOT)}: 当てはまるファイルがありません: {p}" for p in patterns if not matches(p)]


def check_references(errors: list[str]) -> None:
    tests = "".join(p.read_text("utf-8") for p in ROOT.glob("**/test_*.py") if "node_modules" not in p.parts)
    for name in TEST_NAME.findall((ROOT / "AGENTS.md").read_text("utf-8")):
        if f"def {name}(" not in tests:
            errors.append(f"AGENTS.md: テスト {name} がありません")
    docs = [ROOT / "README.md", ROOT / "AGENTS.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "docs/adr").glob("*.md")]
    for path in docs:
        if not path.exists():
            continue
        for target in LINK.findall(path.read_text("utf-8")):
            if not (path.parent / target).exists():
                errors.append(f"{path.relative_to(ROOT)}: リンク先がありません: {target}")


def check_settings(errors: list[str]) -> None:
    settings = json.loads((ROOT / ".claude/settings.json").read_text("utf-8"))
    for group in settings["hooks"]["PreToolUse"]:
        for hook in group["hooks"]:
            m = re.search(r"\$\{CLAUDE_PROJECT_DIR\}/([^\"]+)", hook["command"])
            if not m or not (ROOT / m[1]).exists():
                errors.append(f".claude/settings.json: フックがありません: {hook['command']}")


def main() -> int:
    errors: list[str] = []
    for check in (check_entries, check_named, check_rule_paths, check_references, check_settings):
        check(errors)
    for error in errors:
        print(f"NG {error}")
    if not errors:
        print("AIルール: 問題ありません")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
