import sqlite3
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.seed import seed_db
from app.main import app


EXPECTED_TABLES = {
    "members",
    "books",
    "loans",
    "rooms",
    "bookings",
    "pending_approvals",
    "audit_logs",
    "system_faults",
    "chat_messages",
}


def test_seed_db_creates_schema_and_data(tmp_path):
    db_file = tmp_path / "test_libflow.db"
    seed_db(db_file)
    # Calling seed_db twice must be idempotent
    seed_db(db_file)

    conn = sqlite3.connect(str(db_file))
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert EXPECTED_TABLES.issubset(tables)
        assert conn.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 10
        assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    finally:
        conn.close()


def test_api_endpoints_with_isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "api_test.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("PDF_OUTPUT_DIR", str(pdf_dir))
    get_settings.cache_clear()

    try:
        with TestClient(app) as client:
            res_home = client.get("/")
            assert res_home.status_code == 200
            assert "LibFlow AI" in res_home.text

            res_meta = client.get("/api/meta")
            assert res_meta.status_code == 200
            meta = res_meta.json()
            assert "campus_name" in meta
            assert "model" in meta

            res_state = client.get("/api/state")
            assert res_state.status_code == 200
            state = res_state.json()
            assert len(state["members"]) == 3
            assert len(state["books"]) == 10
            assert len(state["rooms"]) == 4

            res_reset = client.post("/api/reset-demo")
            assert res_reset.status_code == 200
            assert res_reset.json()["status"] == "ok"
    finally:
        get_settings.cache_clear()
