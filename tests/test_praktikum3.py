from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.agent.retriever import DEFAULT_POLICIES, PolicyRetriever
from app.config import get_settings
from app.db.seed import seed_db
from app.main import app
from app.services import library_service
from app.services.pdf_service import (
    generate_booking_pdf,
    generate_loan_pdf,
    resolve_pdf_path,
)


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    db_path = tmp_path / "libflow_test.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("PDF_OUTPUT_DIR", str(pdf_dir))
    get_settings.cache_clear()
    seed_db(db_path)
    yield {"db_path": db_path, "pdf_dir": pdf_dir}
    get_settings.cache_clear()


def test_pdf_path_validation_blocks_traversal(isolated_env):
    with pytest.raises(ValueError):
        resolve_pdf_path("../LN-123.pdf")
    with pytest.raises(ValueError):
        resolve_pdf_path("sub/LN-123.pdf")
    with pytest.raises(ValueError):
        resolve_pdf_path("arbitrary.pdf")

    valid_path = resolve_pdf_path("LN-TEST01.pdf")
    assert valid_path.name == "LN-TEST01.pdf"
    assert valid_path.is_relative_to(isolated_env["pdf_dir"].resolve())


def test_generate_loan_and_booking_pdfs(isolated_env):
    loan_pdf = generate_loan_pdf(
        {
            "loan_id": "LN-ABC123",
            "nim": "2301001",
            "member_name": "Budi Santoso",
            "book_id": "BK-001",
            "book_title": "Clean Code",
            "loan_date": "2026-12-27",
            "due_date": "2027-01-03",
            "status": "BORROWED",
        }
    )
    booking_pdf = generate_booking_pdf(
        {
            "booking_id": "BKNG-XYZ789",
            "nim": "2301001",
            "member_name": "Budi Santoso",
            "room_id": "RM-A",
            "room_name": "Ruang Diskusi Alpha",
            "booking_date": "2026-12-28",
            "start_hour": 9,
            "end_hour": 11,
            "attendees": 4,
            "purpose": "Diskusi Tugas Akhir",
            "status": "CONFIRMED",
        }
    )
    assert loan_pdf.is_file()
    assert loan_pdf.read_bytes().startswith(b"%PDF-")
    assert booking_pdf.is_file()
    assert booking_pdf.read_bytes().startswith(b"%PDF-")


def test_borrow_booking_and_pdf_endpoint(isolated_env):
    db_path = isolated_env["db_path"]
    loan_res = library_service.borrow_book(nim="2301001", book_id="BK-001", db_path=db_path)
    booking_res = library_service.book_room(
        nim="2301001",
        room_id="RM-A",
        booking_date="2026-12-29",
        start_hour=10,
        end_hour=12,
        attendees=4,
        purpose="Rapat Kelompok",
        db_path=db_path,
    )

    client = TestClient(app)
    r_loan = client.get(loan_res["pdf_url"])
    assert r_loan.status_code == 200
    assert r_loan.headers["content-type"].startswith("application/pdf")
    assert r_loan.content.startswith(b"%PDF-")

    r_booking = client.get(booking_res["pdf_url"])
    assert r_booking.status_code == 200
    assert r_booking.headers["content-type"].startswith("application/pdf")
    assert r_booking.content.startswith(b"%PDF-")

    assert client.get("/pdfs/LN-TIDAKADA.pdf").status_code == 404
    assert client.get("/pdfs/invalid.pdf").status_code == 404


def test_policy_retriever_reads_data_policy_and_keeps_fallback(tmp_path, monkeypatch):
    retriever = PolicyRetriever()
    docs = retriever.search("pinjam buku kuota denda", top_k=2)
    sources = {d["source"] for d in docs}
    assert "kebijakan-peminjaman-buku.md" in sources or "kebijakan-ruang-rapat.md" in sources
    assert (get_settings().policy_dir / "kebijakan-peminjaman-buku.md").is_file()
    assert (get_settings().policy_dir / "kebijakan-ruang-rapat.md").is_file()

    # Fallback ke DEFAULT_POLICIES jika folder policy tidak ada
    class FakeSettings:
        policy_dir = tmp_path / "missing_policy_dir"

    monkeypatch.setattr("app.agent.retriever.get_settings", lambda: FakeSettings())
    fallback_docs = retriever._load_docs()
    assert fallback_docs == DEFAULT_POLICIES


def test_fault_toggle_and_audit_logs_in_state(isolated_env):
    client = TestClient(app)
    res_toggle = client.post("/api/faults/catalog_api", json={"enabled": True})
    assert res_toggle.status_code == 200
    assert res_toggle.json()["enabled"] == 1

    state = client.get("/api/state").json()
    assert state["catalog_fault"] is True
    assert state["books"] == []
    assert any(log["event"] == "fault_toggle" for log in state["audit_logs"])

    res_restore = client.post("/api/faults/catalog_api", json={"enabled": False})
    assert res_restore.status_code == 200
    assert res_restore.json()["enabled"] == 0
