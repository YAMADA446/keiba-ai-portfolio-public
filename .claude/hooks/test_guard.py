import json
import subprocess
import sys
import unittest
from pathlib import Path

from guard import reason_to_block

GUARD = Path(__file__).with_name("guard.py")


class GuardTest(unittest.TestCase):
    def test_blocks(self):
        for tool, data in [
            ("Bash", {"command": "cat .env"}),
            ("Bash", {"command": "grep KEY ./.env | head"}),
            ("Bash", {"command": "source .env.local"}),
            ("Bash", {"command": "ls 記録/"}),
            ("Bash", {"command": "docker compose exec api cat /data/youtube/token.json"}),
            ("Bash", {"command": "docker compose exec api ls /data/youtube"}),
            ("Bash", {"command": "git push --force origin main"}),
            ("Bash", {"command": "git push -f"}),
            ("Bash", {"command": "git reset --hard HEAD~1"}),
            ("Bash", {"command": "docker compose down -v"}),
            ("Bash", {"command": "gh repo edit --visibility public"}),
            ("Read", {"file_path": "/work/.env"}),
            ("Read", {"file_path": "/work/記録/a.csv"}),
            ("Edit", {"file_path": "/work/プロンプト/予想/過去版/a.md"}),
            ("Write", {"file_path": "/work/プロンプト/レース選び/過去版/a.md"}),
        ]:
            with self.subTest(data=data):
                self.assertTrue(reason_to_block(tool, data))

    def test_allows(self):
        for tool, data in [
            ("Bash", {"command": "cat .env.example"}),
            ("Bash", {"command": "git push"}),
            ("Bash", {"command": "docker compose -f compose.demo.yaml down"}),
            ("Bash", {"command": "pytest -q tests/test_environment.py"}),
            ("Read", {"file_path": "/work/.env.example"}),
            ("Read", {"file_path": "/work/プロンプト/予想/過去版/a.md"}),
            ("Edit", {"file_path": "/work/backend/app/main.py"}),
            ("Bash", {"command": "cat backend/app/services/youtube.py"}),
        ]:
            with self.subTest(data=data):
                self.assertEqual(reason_to_block(tool, data), "")

    def run_hook(self, text: str) -> int:
        return subprocess.run([sys.executable, str(GUARD)], input=text, text=True, capture_output=True).returncode

    def test_exit_codes(self):
        self.assertEqual(self.run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "cat .env"}})), 2)
        self.assertEqual(self.run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})), 0)
        self.assertEqual(self.run_hook("こわれた入力"), 2)


if __name__ == "__main__":
    unittest.main()
