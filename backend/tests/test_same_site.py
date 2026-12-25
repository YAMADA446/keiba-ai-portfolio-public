"""ほかのサイトからの操作を防ぐ仕組み（main.same_site_only）。"""

import pytest
from app import main
from fastapi.testclient import TestClient


def client(host="localhost", port=8080):
    # nginx は、ブラウザが送った Host（ポートつき）をそのままAPIへ渡す
    return TestClient(main.app, base_url=f"http://{host}:{port}")


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_own_page_and_bridge_pass(env, host):
    # 自分の画面から（Originあり）と、橋渡し・curl から（Originなし）は通す
    c = client(host)
    assert c.get("/api/health").status_code == 200
    assert c.post("/api/ai/beat", json={}, headers={"Origin": f"http://{host}:8080"}).status_code == 200
    assert c.post("/api/ai/beat", json={}).status_code == 200


def test_other_origin_is_rejected(env):
    c = client()
    assert c.post("/api/ai/beat", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    # 送り元を隠した form（Origin: null）も拒む
    assert c.post("/api/ai/beat", json={}, headers={"Origin": "null"}).status_code == 403


def test_dns_rebinding_is_rejected(env):
    # 攻撃者の名前を 127.0.0.1 に向け直すと、Origin と Host の名前がそろう。Host で止める
    c = client("evil.example")
    headers = {"Origin": "http://evil.example:8080"}
    assert c.post("/api/ai/beat", json={}, headers=headers).status_code == 403
    assert c.get("/api/health").status_code == 403


def test_other_local_server_is_rejected(env):
    # 同じMacの別のサーバー（開発サーバーや、悪意のあるパッケージが立てた画面）からの操作も拒む
    c = client()
    assert c.post("/api/ai/beat", json={}, headers={"Origin": "http://localhost:3000"}).status_code == 403
    assert c.post("/api/ai/beat", json={}, headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    # 読むだけなら same-site でも通す（画像や文字の読み込みを壊さない）
    assert c.get("/api/health", headers={"Sec-Fetch-Site": "same-site"}).status_code == 200
    # デモ（:8090）は、自分のポートからなら通る
    assert (
        client(port=8090).post("/api/ai/beat", json={}, headers={"Origin": "http://localhost:8090"}).status_code == 200
    )


def test_cross_site_fetch_is_rejected(env):
    # ブラウザが付ける Sec-Fetch-Site でも止める
    c = client()
    assert c.post("/api/ai/beat", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/api/ai/beat", json={}, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_extra_hosts_can_be_allowed(env, monkeypatch):
    # 別の機器から開くときは、許す名前を環境変数で足す（ポートの公開も別に必要）
    c = client("192.168.1.5")
    assert c.get("/api/health").status_code == 403
    monkeypatch.setenv("ALLOWED_HOSTS", "192.168.1.5")
    assert c.get("/api/health").status_code == 200
    assert c.post("/api/ai/beat", json={}, headers={"Origin": "http://192.168.1.5:8080"}).status_code == 200


def test_broken_origin_is_rejected_not_crashed(env):
    assert client().post("/api/ai/beat", json={}, headers={"Origin": "http://localhost:abc"}).status_code == 403
