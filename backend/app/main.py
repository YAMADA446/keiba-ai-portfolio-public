import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import (
    ai,
    days,
    jobs,
    past,
    picks,
    predictions,
    prompt_edits,
    prompts,
    races,
    review,
    revisions,
    video_settings,
    videos,
    youtube,
)
from app.models import Session
from app.services import ai_queue, connections, prompt_store


@asynccontextmanager
async def lifespan(_: FastAPI):
    # プロンプトの正本はDB。ファイルは、まだDBにないものだけを起動のときに取り込む（ADR 0009）
    with Session.begin() as session:
        if os.getenv("DEMO") != "1":
            prompt_store.seed_from_files(session)
        prompt_store.seed_video(session)  # 動画の台本の初版（ADR 0018）
        connections.load(session)  # 接続を解除したAI（ADR 0025）
    yield


app = FastAPI(title="競馬予想", lifespan=lifespan)
for module in (
    ai,
    days,
    jobs,
    past,
    picks,
    predictions,
    prompt_edits,
    prompts,
    races,
    review,
    revisions,
    video_settings,
    videos,
    youtube,
):
    app.include_router(module.router)


@app.exception_handler(prompt_store.NoPrompt)
async def no_prompt(_: Request, error: prompt_store.NoPrompt):
    return JSONResponse({"detail": str(error)}, 409)


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def allowed_hosts() -> set[str]:
    """開いてよいホスト名。別の機器から開くときは ALLOWED_HOSTS に足す（ポートの公開も別に必要）。"""
    extra = {h.strip().lower() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()}
    return LOCAL_HOSTS | extra


DEFAULT_PORT = {"http": 80, "https": 443}
READ_ONLY = {"GET", "HEAD", "OPTIONS"}
# Google から戻ってくる所（ADR 0012）。ほかのサイトからの移動になるので cross-site を許す。
# 受け付けるのは、この画面で始めた手続き（state と PKCE が合うもの）だけ
OAUTH_CALLBACK = "/api/youtube/callback"


def _site(scheme: str, hostname: str | None, port: int | None) -> tuple[str, int | None]:
    return (hostname or "").lower(), port or DEFAULT_PORT.get(scheme)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """ほかのサイトから、勝手にAIの枠を使われないようにする。

    - Host を許した名前に限る：DNSリバインディング（攻撃者の名前を 127.0.0.1 に向け直す）を止める
    - Origin があれば、Host と同じ名前・同じポートに限る（同じMacの別のサーバーも拒む）。"null" も拒む
    - ブラウザが cross-site と申告した要求は拒む。変更する要求は same-site（別のポート）も拒む
    - Origin のない要求（橋渡し・curl）は、Host が正しければ通す。認証はないので、Mac の中の別のプログラムは防げない
    """
    url = request.url
    host = _site(url.scheme, url.hostname, url.port)
    origin = request.headers.get("origin")
    fetch_site = request.headers.get("sec-fetch-site")
    if origin is not None:
        try:
            o = urlsplit(origin)
            origin_ok = _site(o.scheme, o.hostname, o.port) == host
        except ValueError:  # ポートが数字でないなど、壊れた Origin
            origin_ok = False
    else:
        origin_ok = True
    denied = (
        host[0] not in allowed_hosts()
        or not origin_ok
        or (fetch_site == "cross-site" and not (url.path == OAUTH_CALLBACK and request.method == "GET"))
        or (fetch_site == "same-site" and request.method not in READ_ONLY)
    )
    if denied:
        return JSONResponse({"detail": "ほかのサイトからは操作できません"}, 403)
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"ok": True, "ai": ai_queue.status(), "demo": os.getenv("DEMO") == "1"}
