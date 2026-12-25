import json
import os
import stat
import tempfile
import unittest
from unittest import mock

import ai_bridge as b

OK = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "x",
    "structured_output": {"n": 1},
    "usage": {},
    "modelUsage": {"m": {}},
}


def L(*es):
    return [json.dumps(e) for e in es]


class BridgeTest(unittest.TestCase):
    def test_no_keys_are_passed(self):
        e = b.clean_env(
            {
                "HOME": "/h",
                "ANTHROPIC_API_KEY": "k",
                "ANTHROPIC_AUTH_TOKEN": "t",
                "ANTHROPIC_BASE_URL": "u",
                "CLAUDE_CODE_USE_BEDROCK": "1",
                "CLAUDE_CODE_OAUTH_TOKEN": "o",
            }
        )
        self.assertEqual(e, {"HOME": "/h"})

    def test_voicevox_runs_only_fixed_commands(self):
        with mock.patch.object(b, "docker_path", return_value="/x/docker"):
            self.assertEqual(
                b.voicevox_command("start"), ["/x/docker", "compose", "--profile", "video", "up", "-d", "voicevox"]
            )
            self.assertEqual(b.voicevox_command("stop"), ["/x/docker", "compose", "stop", "voicevox"])
            for bad in ("down", "start; rm -rf /", "", None):
                self.assertIsNone(b.voicevox_command(bad))
        with mock.patch.object(b, "docker_path", return_value=None):
            self.assertIsNone(b.voicevox_command("start"))

    def test_voicevox_result_is_reported_without_keys(self):
        seen = {}

        def fake_run(cmd, **k):
            seen.update(k)
            return mock.Mock(returncode=1, stderr="エラー", stdout="")

        with (
            mock.patch.object(b, "docker_path", return_value="/x/docker"),
            mock.patch.object(b.subprocess, "run", fake_run),
            mock.patch.object(b, "post") as sent,
            mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "PATH": "/usr/bin"}),
        ):
            b.run_voicevox("start")
        self.assertNotIn("ANTHROPIC_API_KEY", seen["env"])
        self.assertEqual(seen["cwd"], b.ROOT)
        sent.assert_called_once_with("/api/ai/voicevox", {"action": "start", "ok": False, "message": "エラー"})

    def test_login_beat_does_not_drop_voicevox_request(self):
        with (
            mock.patch.object(b, "handle"),
            mock.patch.object(b, "statuses", return_value={}),
            mock.patch.object(b, "post", return_value={"ok": True, "voicevox": "stop"}),
            mock.patch.object(b, "run_voicevox") as ran,
        ):
            b.login_thread({"id": 1}, {})
            for t in list(b.threading.enumerate()):
                if t is not b.threading.current_thread() and t.daemon:
                    t.join(timeout=1)
        ran.assert_called_once_with("stop")

    def test_voicevox_runs_one_at_a_time(self):
        with mock.patch.object(b, "post") as sent, mock.patch.object(b, "_run_voicevox") as inner:
            b.VOICEVOX_LOCK.acquire()
            try:
                b.run_voicevox("stop")
            finally:
                b.VOICEVOX_LOCK.release()
        inner.assert_not_called()
        self.assertFalse(sent.call_args.args[1]["ok"])

    def test_plan_only(self):
        ok = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "pro"}
        self.assertEqual(b.plan_problem(ok), "")
        for k, v in (
            ("loggedIn", False),
            ("authMethod", "api_key"),
            ("apiProvider", "bedrock"),
            ("subscriptionType", None),
        ):
            self.assertTrue(b.plan_problem({**ok, k: v}))

    def test_stops_on_billing_signs(self):
        for e in (
            {"type": "system", "subtype": "init", "apiKeySource": "ANTHROPIC_API_KEY"},
            {"type": "rate_limit_event", "rate_limit_info": {"isUsingOverage": True}},
        ):
            with self.assertRaises(RuntimeError):
                b.read_claude(L(e, OK))

    def test_reads(self):
        got = []
        r = b.read_claude(
            L({"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "あ"}}}, OK), got.append
        )
        self.assertEqual((got, r["data"]), (["あ"], {"n": 1}))

    def test_errors(self):
        for lines in ([], L({**OK, "is_error": True}), L({**OK, "stop_reason": "refusal"})):
            with self.assertRaises(RuntimeError):
                b.read_claude(lines)

    def test_no_tools(self):
        c = b.claude_command("claude", dict(model="claude-opus-5-5", effort="low", system="s", schema=None))
        self.assertEqual(c[c.index("--tools") + 1], "")

        self.assertNotIn("--max-budget-usd", c)

    def test_paid_is_capped_and_verified(self):
        c = b.claude_command("claude", dict(model="claude-opus-5-5", effort="low", system="s", paid=True, max_usd=99))
        self.assertEqual(c[c.index("--max-budget-usd") + 1], "2.00")
        with self.assertRaises(RuntimeError):
            b.read_claude(L({"type": "system", "subtype": "init", "apiKeySource": "none"}, OK), paid=True)
        r = b.read_claude(
            L(
                {"type": "system", "subtype": "init", "apiKeySource": "ANTHROPIC_API_KEY"},
                {**OK, "total_cost_usd": 0.3},
            ),
            paid=True,
        )
        self.assertEqual(r["usage"]["paid_usd"], 0.3)

    def test_limit(self):
        for f in (
            lambda: b.read_claude(L({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}, OK)),
            lambda: b.read_claude(L({**OK, "is_error": True, "result": "You've hit your session limit"})),
            lambda: b.read_codex(L({"type": "turn.failed", "error": {"message": "You've hit your usage limit."}})),
        ):
            with self.assertRaises(b.LimitReached):
                f()

    def test_key_only_in_paid_process(self):
        """偽のclaudeを動かし、ふだんはキーが渡らず、承認された仕事にだけ渡ることを確かめる。"""
        with tempfile.TemporaryDirectory() as d:
            fake, env = os.path.join(d, "claude"), os.path.join(d, ".env")
            with open(fake, "w") as f:
                f.write(
                    '#!/bin/sh\nif [ -n "$ANTHROPIC_API_KEY" ]; then k=ANTHROPIC_API_KEY; else k=none; fi\n'
                    'echo \'{"type":"system","subtype":"init","apiKeySource":"\'$k\'"}\'\n'
                    "echo '" + json.dumps({**OK, "total_cost_usd": 0.1}) + "'\n"
                )
            os.chmod(fake, stat.S_IRWXU)
            with open(env, "w") as f:
                f.write("# ANTHROPIC_API_KEY=no\nANTHROPIC_API_KEY=abc\n")
            job = dict(provider="claude", model="claude-opus-5-5", effort="low", system="s", prompt="p")
            real = b.api_key
            with (
                mock.patch.object(b, "find_claude", lambda: fake),
                mock.patch.object(b, "auth_problem", lambda c: ""),
                mock.patch.object(b, "api_key", lambda: real(env)),
            ):
                self.assertNotIn("paid_usd", b.run(job, print)["usage"])
                self.assertEqual(b.run({**job, "paid": True, "max_usd": 1}, print)["usage"]["paid_usd"], 0.1)

    def test_codex(self):
        r = b.read_codex(
            L(
                {"type": "item.completed", "item": {"type": "agent_message", "text": '{"n":1}'}},
                {"type": "turn.completed", "usage": {}},
            ),
            schema={},
        )
        self.assertEqual(r["text"], '{"n":1}')
        with self.assertRaises(RuntimeError):
            b.read_codex(L({"type": "item.started", "item": {"type": "web_search"}}))
        c = b.codex_command(dict(effort="high"), "f")
        self.assertIn('web_search="disabled"', c)
        self.assertEqual(c[c.index("-s") + 1], "read-only")

    def test_agy(self):
        ok = {"event": "result", "result": {"status": "SUCCESS", "response": "x", "structured_output": {"n": 1}}}
        self.assertEqual(b.read_agy(L(ok), schema={"a": 1})["data"], {"n": 1})
        b.read_agy(L({"event": "step_update", "step_update": {"step_type": "finish"}}, ok))
        got = []
        b.read_agy(
            L({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "あ"}}, ok),
            got.append,
        )
        self.assertEqual(got, ["あ"])
        for bad in (
            {"event": "step_update", "step_update": {"step_type": "search_web"}},
            {"event": "step_update", "step_update": {}},
        ):
            with self.assertRaises(RuntimeError):
                b.read_agy(L(bad, ok))
        with self.assertRaises(b.LimitReached):
            b.read_agy(L({"event": "result", "result": {"status": "ERROR", "error": "quota exceeded"}}))

    def test_agy_error_is_not_called_a_tool(self):
        """エラーの知らせは道具ではない。枠切れなら枠切れと伝える。どの場合も回答は使わない。"""
        step = {"event": "step_update", "step_update": {"step_type": "error_message"}}
        limit = "Individual quota reached. Resets in 167h14m59s."
        with self.assertRaisesRegex(b.LimitReached, "167h"):
            b.read_agy(L(step, {"event": "result", "result": {"status": "ERROR", "error": limit}}))
        # 最後の知らせが届かなくても、エラーの中身から枠切れと分かる
        with self.assertRaises(b.LimitReached):
            b.read_agy(L({"event": "step_update", "step_update": {"step_type": "error_message", "text_delta": limit}}))
        detail = {"event": "step_update", "step_update": {"step_type": "error_message", "text_delta": limit}}
        with self.assertRaises(b.LimitReached):
            b.read_agy(L(detail, {"event": "result", "result": {"status": "ERROR"}}))
        ok = {"event": "result", "result": {"status": "SUCCESS", "response": "x"}}
        with self.assertRaisesRegex(RuntimeError, "Geminiの中でエラー"):
            b.read_agy(L(step, ok))
        # 長い文の後ろにあっても枠切れと分かる。エラーの中身（アカウント名など）は出さない
        for tail, kind in ((limit, b.LimitReached), ("", RuntimeError)):
            noisy = {"step_type": "error_message", "text_delta": "dummy@example.com " + "x" * 400 + tail}
            with self.assertRaises(kind) as caught:
                b.read_agy(L({"event": "step_update", "step_update": noisy}, ok))
            self.assertNotIn("dummy", str(caught.exception))
        # エラーの後でも、道具を使えば道具として止める
        with self.assertRaisesRegex(RuntimeError, "道具"):
            b.read_agy(L(step, {"event": "step_update", "step_update": {"step_type": "search_web"}}, ok))

    def test_model_is_passed_and_checked(self):
        with mock.patch.object(b, "agy_path", return_value="agy"), mock.patch.dict(os.environ, {}, clear=True):
            c = b.agy_command(dict(system="s", prompt="p", model="gemini-4-hydrogen-high"), "")
            self.assertEqual(c[c.index("--model") + 1], "gemini-4-hydrogen-high")
            self.assertNotIn("--model", b.agy_command(dict(system="s", prompt="p", model=None), ""))
        # 許可した一覧にないモデルは渡さない（別請求のモデルを指定させない）
        with self.assertRaises(RuntimeError):
            b.claude_command("claude", dict(model="claude-other-9", effort="low", system="s"))
        with self.assertRaises(RuntimeError):
            b.agy_command(dict(system="s", prompt="p", model="claude-opus-5-5"), "")
        # 先頭が「-」など、設定と読まれるおそれのある名前は渡さない
        for bad in ("--dangerously-skip-permissions", "a b", "", "x" * 80):
            with self.assertRaises(RuntimeError):
                b.claude_command("claude", dict(model=bad, effort="low", system="s"))
            with self.assertRaises(RuntimeError):
                b.agy_command(dict(system="s", prompt="p", model=bad), "")

    def test_agy_billing_settings(self):
        for text, stop in (
            ('{"useG1Credits": true}', True),
            ('{"modelProvider": "gemini"}', True),
            ("[]", True),
            ("x", True),
            ("{}", False),
        ):
            with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
                f.write(text)
                f.flush()
                self.assertEqual(bool(b.agy_settings_problem(f.name)), stop)
        self.assertEqual(b.agy_settings_problem("/nonexistent"), "")

    def test_others_cannot_be_paid(self):
        for p in ("chatgpt", "gemini"):
            with self.assertRaises(RuntimeError):
                b.run(dict(provider=p, paid=True, max_usd=1, effort="low", system="", prompt=""), print)

    def test_login_info(self):
        t = "link\n \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n"
        self.assertIsNone(b.login_info(t, True))
        self.assertEqual(
            b.login_info(t + "   \x1b[94mABCD-12345\x1b[0m\n", True),
            {"url": "https://auth.openai.com/codex/device", "code": "ABCD-12345"},
        )
        self.assertIsNone(b.login_info("http://localhost:1455", False))
        self.assertIsNone(b.login_info("https://evil.example/x", False))

    def test_stop_login_kills_children(self):
        import subprocess
        import threading
        import time

        with (
            mock.patch.object(
                b, "login_command", lambda n, d: (["/bin/sh", "-c", "sleep 47 & wait"], {"PATH": "/bin:/usr/bin"})
            ),
            mock.patch.object(b, "codex_problem", lambda: "ChatGPTにログインしていません"),
        ):
            errs = []

            def go():
                try:
                    b.login("chatgpt", False, print, 1)
                except RuntimeError as e:
                    errs.append(str(e))

            t = threading.Thread(target=go)
            t.start()
            time.sleep(0.5)
            b.stop_login(2)  # 別の番号では止まらない
            self.assertTrue(t.is_alive())
            b.stop_login(1)
            t.join(5)
        self.assertEqual(len(errs), 1)
        time.sleep(0.3)
        self.assertEqual(subprocess.run(["pgrep", "-f", "^sleep 47$"], capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
