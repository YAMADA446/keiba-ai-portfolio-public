# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## Claude Code だけの補足

- 編集するファイルに応じたルールが `.claude/rules/` から自動で読み込まれる
- 採点・人気・AI呼び出しに触れたら `blind-guard`、料金・認証・外部コマンドに触れたら `billing-guard` に確認させる
- 券種を足すときは `/add-bet-type`、採点を変えるときは `/change-scoring-rule`、仕上げは `/verify` を使う
