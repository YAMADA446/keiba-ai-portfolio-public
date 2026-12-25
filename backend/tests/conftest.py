import pytest
from app import main, models
from app.services import ai_queue
from app.video import render
from fastapi.testclient import TestClient
from helpers import STANDARD
from pages import PAGES
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool


@pytest.fixture
def html():
    """架空のページを名前で返す。"""
    return PAGES.__getitem__


@pytest.fixture
def env(tmp_path, monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    models.Base.metadata.create_all(eng)
    models.Session.configure(bind=eng)
    monkeypatch.setenv("RACES_DIR", str(tmp_path))
    monkeypatch.setenv("PROMPT_DIR", str(tmp_path))
    monkeypatch.setenv("ASSET_UPLOAD_DIR", str(tmp_path / "uploads"))  # 本物の素材を読まない・書かない
    monkeypatch.setattr(render, "use_dictionary", lambda accents: None)  # 本物の VOICEVOX の辞書に触れない
    monkeypatch.setattr(ai_queue.bridge, "last_seen", None)
    monkeypatch.setattr(ai_queue.bridge, "disconnected", set())
    # 標準のファイルも、取り込みと同じ検査に通るものだけを使う（ADR 0009）
    (tmp_path / "競馬予想アナリストVer.1.6.md").write_text(STANDARD)
    # 本番と同じく localhost で開く（main.same_site_only が知らない名前を拒むため）
    return TestClient(main.app, base_url="http://localhost"), tmp_path
