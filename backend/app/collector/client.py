"""JRA公式だけを、間隔をあけて読む。"""

import hashlib
import os
import time
from pathlib import Path

import httpx

BASE = "https://www.jra.go.jp"
ALLOWED = {f"/JRADB/access{x}.html" for x in "DSUKO5"}
WAIT = 3.0


class JraClient:
    def __init__(self, cache_dir: str | None = None):
        self.dir = Path(cache_dir or os.getenv("CACHE_DIR", "/tmp/jra-cache"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.http = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=False)
        self.last = 0.0

    def get(self, path: str, cname: str, max_age: float, keep: bool = True) -> str:
        """max_age秒以内の保存済みページがあれば再利用する。keep=False なら保存も再利用もしない（過去の結果）。"""
        if path not in ALLOWED:
            raise ValueError(f"許可していないページ: {path}")
        f = self.dir / (hashlib.sha256(f"{path}|{cname}".encode()).hexdigest() + ".html")
        if keep and f.exists() and time.time() - f.stat().st_mtime < max_age:
            return f.read_text("utf-8")
        for attempt in range(3):
            time.sleep(max(0, WAIT - (time.monotonic() - self.last)))
            try:
                r = self.http.post(BASE + path, data={"cname": cname})
                self.last = time.monotonic()
                if r.status_code == 200:
                    break
                err = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                self.last = time.monotonic()
                err = type(e).__name__
            if attempt == 2:
                raise RuntimeError(f"JRAのページを取得できません（{err}）: {cname}")
            time.sleep(5 * (attempt + 1))
        text = r.content.decode("cp932", "replace")
        if "パラメータエラー" in text:
            raise RuntimeError(f"JRAがエラーを返しました: {cname}")
        if not keep:
            return text
        tmp = f.with_suffix(".tmp")
        tmp.write_text(text, "utf-8")
        tmp.replace(f)
        return text
