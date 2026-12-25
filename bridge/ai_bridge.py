#!/usr/bin/env python3
"""アプリの仕事を、このMacでログイン済みのAI（Claude・ChatGPT・Gemini）に渡す橋渡し役。

ふだんはアカウントのログインだけを使う。APIキーを使うのは、画面で確認された1回の仕事だけ。
標準ライブラリだけで動く。
"""

import atexit
import contextlib
import glob
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

BASE = os.environ.get("KEIBA_URL", "http://127.0.0.1:8080")
HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 900
MAX_USD = 2.0
AGY_SETTINGS = os.path.expanduser("~/.gemini/antigravity-cli/settings.json")
CODEX_HOME = os.path.expanduser("~/.keiba/codex")
LIMIT = re.compile(
    r"hit your .{0,40}limit|usage limit|rate limit|quota|RESOURCE_EXHAUSTED|usage_limit_reached|limit reached", re.I
)
CODEX_OFF = [
    "shell_tool",
    "unified_exec",
    "apps",
    "browser_use",
    "browser_use_external",
    "computer_use",
    "plugins",
    "remote_plugin",
    "hooks",
    "image_generation",
    "view_image",
    "multi_agent",
    "goals",
    "skill_search",
    "tool_suggest",
    "in_app_browser",
]


MODEL_NAME = re.compile(r"[a-z0-9][a-z0-9.\-]{0,63}")
# 月額プランのログインで使うモデルだけ。アプリの一覧（backend/app/llm/catalog.py）と同じにする（テストで確かめる）
ALLOWED_MODELS = {
    "claude": {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"},
    "gemini": {
        "gemini-4-hydrogen-low",
        "gemini-4-hydrogen-medium",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-xhigh",
    },
}


def model_name(model, provider):
    """CLIへ渡すモデル名。設定と読まれる形（先頭の「-」、空白など）と、許していないモデルは渡さない。"""
    if not isinstance(model, str) or not MODEL_NAME.fullmatch(model):
        raise RuntimeError("モデルの名前が正しくありません")
    if model not in ALLOWED_MODELS[provider]:
        raise RuntimeError(f"使うことを許していないモデルです（{model}）")
    return model


class LimitReached(RuntimeError):
    """プランの枠を使い切った。"""


def clean_env(src=os.environ):
    """必要な変数だけを渡す。APIキーや別の請求先の設定は、どれも引き継がない。"""
    return {k: src[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "PATH") if k in src}


ENV_FILE = os.path.join(HERE, "..", ".env")


def api_key(path=ENV_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*ANTHROPIC_API_KEY\s*=\s*(.*?)\s*$", line)
                if m and m[1].strip("\"'"):
                    return m[1].strip("\"'")
    except OSError:
        pass
    return ""


def find_claude():
    found = [os.environ["CLAUDE_BIN"]] if os.environ.get("CLAUDE_BIN") else []
    ext = glob.glob(os.path.expanduser("~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude"))
    found += sorted(
        ext, key=lambda p: [int(x) for x in re.findall(r"claude-code-(\d+)\.(\d+)\.(\d+)", p)[0]], reverse=True
    )
    for p in found:
        r = subprocess.run([p, "--version"], capture_output=True, text=True, env=clean_env())
        m = re.match(r"(\d+)\.(\d+)", r.stdout)
        if m and (int(m[1]), int(m[2])) >= (2, 1):
            return p
    raise SystemExit("Claude Code 2.1以上が見つかりません")


def plan_problem(status):
    """プランのログインでなければ、その理由を返す。"""
    if not status.get("loggedIn"):
        return "Claude Codeにログインしていません"
    if (
        status.get("authMethod") != "claude.ai"
        or status.get("apiProvider") != "firstParty"
        or not status.get("subscriptionType")
    ):
        return "月額プランのログインではないため、別請求を避けて止めました"
    return ""


def auth_problem(claude):
    r = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, env=clean_env(), timeout=60)
    try:
        return plan_problem(json.loads(r.stdout))
    except ValueError:
        return "Claude Codeのログイン状態を確認できません"


def claude_command(claude, job):
    c = [
        claude,
        "-p",
        "--model",
        model_name(job["model"], "claude"),
        "--effort",
        job["effort"],
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--tools",
        "",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--disable-slash-commands",
        "--system-prompt",
        job["system"],
    ]
    if job.get("schema"):
        c += ["--json-schema", json.dumps(job["schema"])]
    if job.get("paid"):
        c += ["--max-budget-usd", f"{min(float(job['max_usd']), MAX_USD):.2f}"]
    return c


def lines_of(lines):
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict):
            yield e


def fail_text(text):
    text = str(text or "原因不明")[:300]
    raise (LimitReached if LIMIT.search(text) else RuntimeError)(text)


def read_claude(lines, on_text=lambda t: None, paid=False):
    """支払い方法が、確認された内容と違えば、すぐ止める。"""
    limits, r = {}, None
    want = "ANTHROPIC_API_KEY" if paid else "none"
    for e in lines_of(lines):
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init" and e.get("apiKeySource") != want:
            raise RuntimeError("支払い方法が想定と違うため止めました")
        if t == "rate_limit_event" and not paid:
            limits = e.get("rate_limit_info", {})
            if limits.get("isUsingOverage"):
                raise RuntimeError("プランの枠を超えて追加課金になるため止めました")
            if limits.get("status") == "rejected":
                raise LimitReached("Claudeの月額プランの枠を使い切りました")
        if t == "stream_event":
            d = e.get("event", {}).get("delta", {})
            if d.get("type") == "text_delta":
                on_text(d["text"])
        if t == "result":
            r = e
    if not r:
        raise RuntimeError("Claudeの回答が途中で終わりました")
    if r.get("is_error") or r.get("subtype") != "success":
        fail_text(r.get("result") or r.get("subtype"))
    if r.get("stop_reason") in ("refusal", "max_tokens"):
        raise RuntimeError("AIが回答を断りました" if r["stop_reason"] == "refusal" else "AIの回答が途中で切れました")
    u = r.get("usage", {})
    use = {
        "input": u.get("input_tokens"),
        "output": u.get("output_tokens"),
        "cache_read": u.get("cache_read_input_tokens"),
        "cache_write": u.get("cache_creation_input_tokens"),
        "served_by": "+".join(r.get("modelUsage", {})) or "不明",
        "windows": {k: v.get("utilization") for k, v in (limits.get("unifiedWindows") or {}).items()},
    }
    if paid:
        use["paid_usd"] = r.get("total_cost_usd")
    return {"text": r.get("result") or "", "data": r.get("structured_output"), "usage": use}


def codex_path():
    p = os.path.join(HERE, "node_modules", ".bin", "codex")
    return p if os.path.exists(p) else ""


def codex_env():
    os.makedirs(CODEX_HOME, mode=0o700, exist_ok=True)
    return {**clean_env(), "CODEX_HOME": CODEX_HOME}


def codex_problem():
    if not codex_path():
        return "Codexが入っていません。./start.sh を実行してください"
    r = subprocess.run([codex_path(), "login", "status"], capture_output=True, text=True, env=codex_env(), timeout=60)
    t = r.stdout + r.stderr
    if r.returncode:
        return "ChatGPTにログインしていません"
    return "" if "ChatGPT" in t else "ChatGPTのアカウントではないログインのため、別請求を避けて止めました"


def codex_command(job, schema_file):
    c = [
        codex_path(),
        "exec",
        "--json",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "-s",
        "read-only",
        "-c",
        'web_search="disabled"',
        "-c",
        f'model_reasoning_effort="{job["effort"]}"',
    ]
    for f in CODEX_OFF:
        c += ["--disable", f]
    if os.environ.get("KEIBA_CHATGPT_MODEL"):
        c += ["-m", os.environ["KEIBA_CHATGPT_MODEL"]]
    if schema_file:
        c += ["--output-schema", schema_file]
    return [*c, "-"]


def structured(text, schema):
    if not schema:
        return None
    try:
        return json.loads(text)
    except ValueError as error:
        raise RuntimeError("AIの回答の形が正しくありません") from error


def read_codex(lines, on_text=lambda t: None, schema=None):
    text, use, err, done = "", {}, "", False
    for e in lines_of(lines):
        t, item = e.get("type", ""), e.get("item") or {}
        if t.startswith("item."):
            k = item.get("type")
            if k == "agent_message" and t == "item.completed":
                text = item.get("text", "")
            elif k not in ("agent_message", "reasoning", "error"):
                raise RuntimeError(f"AIが道具（{k}）を使ったため、公平な採点にならず止めました")
        elif t == "turn.completed":
            use, done = e.get("usage", {}), True
        elif t == "turn.failed":
            err = (e.get("error") or {}).get("message") or "失敗"
        elif t == "error":
            err = e.get("message", "")
    if not done:
        fail_text(err or "ChatGPTの回答が途中で終わりました")
    data = structured(text, schema)
    if not schema:
        on_text(text)
    return {
        "text": text,
        "data": data,
        "usage": {
            "input": use.get("input_tokens"),
            "output": use.get("output_tokens"),
            "cache_read": use.get("cached_input_tokens"),
            "served_by": os.environ.get("KEIBA_CHATGPT_MODEL") or "ChatGPT（既定のモデル）",
        },
    }


def agy_path():
    p = os.path.expanduser("~/.local/bin/agy")
    return shutil.which("agy") or (p if os.path.exists(p) else "")


def agy_settings_problem(path=AGY_SETTINGS):
    """別請求になる設定だけを見る。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        return "Antigravity CLIの設定を読めないため、別請求を避けて止めました"
    if d.get("useG1Credits"):
        return "Antigravity CLIでAIクレジットがオンのため、別請求を避けて止めました"
    return "Antigravity CLIがAPIキーの設定のため、別請求を避けて止めました" if d.get("modelProvider") else ""


def agy_problem():
    if not agy_path():
        return "Antigravity CLIが入っていません"
    bad = agy_settings_problem()
    if bad:
        return bad
    r = subprocess.run(
        [agy_path(), "models"], capture_output=True, text=True, env=clean_env(), timeout=60, stdin=subprocess.DEVNULL
    )
    return "" if r.returncode == 0 and r.stdout.strip() else "Googleにログインしていません"


def agy_command(job, schema_file):
    c = [
        agy_path(),
        "-p",
        job["system"] + "\n\n" + job["prompt"],
        "--output-format",
        "stream-json",
        "--mode",
        "plan",
        "--sandbox",
        "--disable-slash-commands",
        "--print-timeout",
        "14m",
    ]
    # 画面で選んだモデル。選んでいない仕事（台本など）は、環境変数か Antigravity CLI の既定
    model = job["model"] if job.get("model") is not None else os.environ.get("KEIBA_GEMINI_MODEL")
    if model is not None:
        c += ["--model", model_name(model, "gemini")]
    return c + (["--json-schema", schema_file] if schema_file else [])


def agy_limit(text):
    """枠切れなら、戻るまでの時間だけを取り出して伝える。元の文は出さない。"""
    if LIMIT.search(text):
        wait = re.search(r"Resets in ((?:\d+[dhms])+)", text)
        raise LimitReached("Geminiの枠を使い切りました" + (f"（あと {wait[1]} で戻ります）" if wait else ""))


def read_agy(lines, on_text=lambda t: None, schema=None):
    r, model, trouble = None, "Gemini（既定のモデル）", ""
    for e in lines_of(lines):
        k = e.get("event")
        if k == "init":
            model = (e.get("init") or {}).get("model") or model
        elif k == "step_update":
            st = e.get("step_update") or {}
            # エラーの知らせ（枠切れなど）は道具ではない。理由は最後の result で分かるので、そこまで読む
            if st.get("step_type") == "error_message":
                trouble = json.dumps(st, ensure_ascii=False)
                continue
            # finish は、決まった形の回答を出すだけの動作
            if st.get("step_type") not in ("user_input", "agent_response", "checkpoint", "finish"):
                raise RuntimeError(f"AIが道具（{st.get('step_type')}）を使ったため、公平な採点にならず止めました")
            if not schema and st.get("step_type") == "agent_response" and st.get("text_delta"):
                on_text(st["text_delta"])
        elif k == "result":
            r = e.get("result") or {}
    failed = bool(r) and r.get("status") != "SUCCESS"
    if failed or trouble:
        agy_limit(f"{r.get('error') or '' if r else ''} {trouble}")
    if failed:
        fail_text(r.get("error") or r.get("status"))
    if trouble:  # 成功と届いても、エラーをはさんだ回答は使わない。中身は、秘密の値が混ざるおそれがあるので出さない
        raise RuntimeError("Geminiの中でエラーが起きたため、回答を使いませんでした。少し待ってやり直してください")
    if not r:
        raise RuntimeError("Geminiの回答が途中で終わりました")
    data = r.get("structured_output") if schema else None
    if schema and not isinstance(data, dict):
        data = structured(r.get("response", ""), schema)
    u = r.get("usage", {})
    return {
        "text": r.get("response") or "",
        "data": data,
        "usage": {
            "input": u.get("input_tokens"),
            "output": u.get("output_tokens"),
            "cache_read": u.get("cache_read_tokens"),
            "served_by": model,
        },
    }


def execute(cmd, stdin, env, reader):
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile("w+") as err:
        p = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=cwd,
        )
        timer = threading.Timer(TIMEOUT, p.kill)
        timer.start()
        try:
            try:
                p.stdin.write(stdin)
                p.stdin.close()
            except BrokenPipeError:
                pass
            return reader(p.stdout)
        finally:
            timer.cancel()
            p.kill()
            p.wait()


def run(job, on_text):
    name, schema, paid = job["provider"], job.get("schema"), bool(job.get("paid"))
    with tempfile.TemporaryDirectory() as d:
        sf = ""
        if schema:
            sf = os.path.join(d, "schema.json")
            with open(sf, "w", encoding="utf-8") as f:
                json.dump(schema, f, ensure_ascii=False)
        if name == "claude":
            c, env = find_claude(), clean_env()
            if paid:
                key = api_key()
                if not key:
                    raise RuntimeError(".env に ANTHROPIC_API_KEY がありません")
                env["ANTHROPIC_API_KEY"] = key
            else:
                bad = auth_problem(c)
                if bad:
                    raise RuntimeError(bad)
            return execute(claude_command(c, job), job["prompt"], env, lambda o: read_claude(o, on_text, paid))
        if paid:
            raise RuntimeError("APIキーでの追加請求は、Claudeだけに対応しています")
        if name not in ("chatgpt", "gemini"):
            raise RuntimeError("対応していないAIです")
        bad = codex_problem() if name == "chatgpt" else agy_problem()
        if bad:
            raise RuntimeError(bad)
        if name == "gemini":
            return execute(agy_command(job, sf), "", clean_env(), lambda o: read_agy(o, on_text, schema))
        return execute(
            codex_command(job, sf),
            job["system"] + "\n\n" + job["prompt"],
            codex_env(),
            lambda o: read_codex(o, on_text, schema),
        )


def statuses():
    def safe(f):
        try:
            return f()
        except SystemExit as e:
            return str(e)
        except Exception as e:
            return f"確認できません（{type(e).__name__}）"

    return {
        "claude": safe(lambda: auth_problem(find_claude())),
        "chatgpt": safe(codex_problem),
        "gemini": safe(agy_problem),
    }


_login_lock = threading.Lock()
_login = {"proc": None, "job": None}


def login_info(text, device):
    """公式の表示から、画面に出すリンクとコードだけを取り出す。"""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    urls = re.findall(r"https://(?:auth\.openai\.com|claude\.ai|claude\.com|platform\.claude\.com)/[^\s'\"]+", text)
    code = re.search(r"^\s*([A-Z0-9]{4}-[A-Z0-9]{4,6})\s*$", text, re.M)
    if not urls or (device and not code):
        return None
    return {"url": urls[0], "code": code[1] if device else ""}


def login_command(name, device):
    if name == "chatgpt":
        if not codex_path():
            raise RuntimeError("Codexが入っていません。./start.sh を実行してください")
        return [codex_path(), "login"] + (["--device-auth"] if device else []), codex_env()
    if name == "claude" and not device:
        return [find_claude(), "auth", "login", "--claudeai"], clean_env()
    raise RuntimeError("このログイン方法には対応していません")


def login(name, device, show, job_id=None):
    """公式のログインを動かす。パスワードやトークンは、この橋渡しを通らない。"""
    if name == "gemini" and not device:
        if not agy_path():
            raise RuntimeError("Antigravity CLIが入っていません")
        # 公式のログインは対話式なので、ターミナルを開いて本人に任せる
        script = f'tell application "Terminal"\nactivate\ndo script {json.dumps(shlex.quote(agy_path()))}\nend tell'
        subprocess.run(["osascript", "-e", script], check=True, timeout=30, capture_output=True)
        return "開いたターミナルでGoogleにログインしてください"
    cmd, env = login_command(name, device)
    stop_login()  # 前のログインが残っていれば、新しいほうを優先する
    # npmの入口は子を作るので、まとめて止められるようにグループを分ける
    p = subprocess.Popen(
        cmd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    )
    with _login_lock:
        _login.update(proc=p, job=job_id)
    timer = threading.Timer(900 if device else 300, kill_group, [p])
    timer.start()
    try:
        text, shown = "", False
        for line in p.stdout:
            text += line
            info = None if shown else login_info(text, device)
            if info:
                shown = True
                show(info)
        p.wait()
    finally:
        timer.cancel()
        kill_group(p)
        with _login_lock:
            if _login["proc"] is p:
                _login.update(proc=None, job=None)
    bad = codex_problem() if name == "chatgpt" else auth_problem(cmd[0])
    if bad:
        raise RuntimeError("ログインが完了しませんでした。別の方法を試してください" if "ログインして" in bad else bad)
    return "ログインしました"


def kill_group(p):
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(p.pid, signal.SIGTERM)


def stop_login(job_id=None):
    with _login_lock:
        p = _login["proc"] if job_id is None or _login["job"] == job_id else None
    if p:
        kill_group(p)
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)


def post(path, body):
    req = urllib.request.Request(
        BASE + path, json.dumps(body, ensure_ascii=False).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def handle(job):
    path, buf, last = f"/api/ai/{job['id']}", [], [time.monotonic()]

    def on_text(t):
        buf.append(t)
        if time.monotonic() - last[0] > 0.2:
            post(path + "/chunk", {"text": "".join(buf)})
            buf.clear()
            last[0] = time.monotonic()

    try:
        if job.get("login"):

            def show(info):
                return post(path + "/chunk", {"text": json.dumps(info)})

            post(path + "/done", {"text": login(job["provider"], bool(job.get("device")), show, job["id"])})
        else:
            post(path + "/done", run(job, on_text))
    except LimitReached as e:
        post(path + "/fail", {"error": str(e)[:500], "limit": True})
    except (Exception, SystemExit) as e:
        with contextlib.suppress(urllib.error.HTTPError):  # 取り消し済みなら何もしない
            post(path + "/fail", {"error": str(e)[:500]})


# 画面から頼まれたときに動かす、VOICEVOX の起動と停止（ADR 0011）。決まったこの2つだけを動かす
ROOT = os.path.dirname(HERE)
VOICEVOX_COMMANDS = {
    "start": ["compose", "--profile", "video", "up", "-d", "voicevox"],
    "stop": ["compose", "stop", "voicevox"],
}


def docker_path():
    path = os.pathsep.join([os.path.expanduser("~/.rd/bin"), os.environ.get("PATH", "")])
    return shutil.which("docker", path=path)


def voicevox_command(action):
    """頼みごとを、決まったコマンドにする。知らない頼みごとは動かさない。"""
    docker = docker_path()
    if action not in VOICEVOX_COMMANDS or not docker:
        return None
    return [docker, *VOICEVOX_COMMANDS[action]]


VOICEVOX_LOCK = threading.Lock()  # 起動と停止を、同時に動かさない


def on_beat_reply(reply):
    """合図の返事に VOICEVOX の頼みごとがあれば、別に動かす。合図を送る所は、どこもこれを通す。"""
    action = reply.get("voicevox") if isinstance(reply, dict) else None
    if action in VOICEVOX_COMMANDS:
        threading.Thread(target=run_voicevox, args=(action,), daemon=True).start()


def run_voicevox(action):
    if not VOICEVOX_LOCK.acquire(blocking=False):
        with contextlib.suppress(OSError, ValueError):
            post("/api/ai/voicevox", {"action": action, "ok": False, "message": "前の起動・停止が終わっていません"})
        return
    try:
        _run_voicevox(action)
    finally:
        VOICEVOX_LOCK.release()


def _run_voicevox(action):
    cmd = voicevox_command(action)
    if cmd is None:
        ok, message = False, "docker が見つかりません"
    else:
        env = clean_env()
        env["PATH"] = os.pathsep.join([os.path.dirname(cmd[0]), env.get("PATH", "")])
        try:
            done = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=900)
            ok = done.returncode == 0
            message = "" if ok else (done.stderr or done.stdout)[-500:]
        except subprocess.TimeoutExpired:
            ok, message = False, "時間がかかりすぎました（15分）"
    with contextlib.suppress(OSError, ValueError):
        post("/api/ai/voicevox", {"action": action, "ok": ok, "message": message})


def login_thread(job, state):
    try:
        handle(job)
        state.update(providers=statuses())
        on_beat_reply(post("/api/ai/beat", state))
    except (OSError, ValueError) as e:
        print("ログイン結果を送れません:", type(e).__name__, file=sys.stderr, flush=True)


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    atexit.register(stop_login)
    print("橋渡しを開始しました", flush=True)
    state = {"providers": statuses(), "paid_key": bool(api_key())}

    def beat():
        n = 0
        while True:
            try:
                if n % 12 == 11:
                    state.update(providers=statuses(), paid_key=bool(api_key()))
                on_beat_reply(post("/api/ai/beat", state))
            except (OSError, ValueError):
                pass
            n += 1
            time.sleep(5)

    threading.Thread(target=beat, daemon=True).start()
    first = True
    while True:
        try:
            job = post("/api/ai/claim", {"restart": first})
            first = False
            if job:
                if job.get("cancel_login"):
                    stop_login(job["cancel_login"])
                elif job.get("login"):  # 待っている間も予想できるよう、別に動かす
                    threading.Thread(target=login_thread, args=(job, state), daemon=True).start()
                else:
                    handle(job)
                continue
        except (OSError, ValueError) as e:
            print("アプリに接続できません:", e, file=sys.stderr, flush=True)
            time.sleep(3)
        time.sleep(1)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        main()
