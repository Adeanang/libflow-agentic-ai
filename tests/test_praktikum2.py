from datetime import date, timedelta
import json
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest

from app.agent import graph as agent_graph
from app.agent.guardrails import evaluate_booking_guardrail, evaluate_borrow_guardrail
from app.agent.llm import get_llm_client
from app.config import get_settings
from app.db.seed import seed_db
from app.main import app
from app.mcp_server import server as mcp_server
from app.services import library_service


def _isolated_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_p2.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("PDF_OUTPUT_DIR", str(pdf_dir))
    get_settings.cache_clear()
    seed_db(db_file)
    return db_file


def _make_fake_llm_client(responses: list[dict]):
    """Membuat mock OpenAI client yang mengembalikan tool_calls atau jawaban teks."""
    idx = {"i": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            spec = responses[min(idx["i"], len(responses) - 1)]
            idx["i"] += 1
            tool_calls = None
            if spec.get("tool_calls"):
                tool_calls = [
                    SimpleNamespace(
                        id=tc["id"],
                        function=SimpleNamespace(
                            name=tc["name"],
                            arguments=json.dumps(tc["arguments"]),
                        ),
                    )
                    for tc in spec["tool_calls"]
                ]
            msg = SimpleNamespace(content=spec.get("content", ""), tool_calls=tool_calls)
            usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage)

    return SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))


def test_llm_client_requires_api_key_and_builds_client(monkeypatch):
    monkeypatch.setenv("SUMOPOD_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SUMOPOD_API_KEY"):
        get_llm_client()

    monkeypatch.setenv("SUMOPOD_API_KEY", "sk-test-offline")
    get_settings.cache_clear()
    client = get_llm_client()
    assert client.api_key == "sk-test-offline"
    get_settings.cache_clear()


def test_guardrails_borrow_and_booking(tmp_path, monkeypatch):
    _isolated_env(tmp_path, monkeypatch)
    try:
        clean_member = {"nim": "2301001", "name": "Budi", "fine_amount": 0, "active_loans_count": 0}
        fined_member = {"nim": "2301002", "name": "Siti", "fine_amount": 15000, "active_loans_count": 1}

        assert evaluate_borrow_guardrail(clean_member, {})[0] is False
        need_hitl, reason = evaluate_borrow_guardrail(fined_member, {})
        assert need_hitl is True
        assert "denda" in reason.lower()

        assert evaluate_booking_guardrail(clean_member, 9, 11)[0] is False
        need_hitl_room, reason_room = evaluate_booking_guardrail(clean_member, 9, 12)
        assert need_hitl_room is True
        assert "durasi" in reason_room.lower()
    finally:
        get_settings.cache_clear()


def test_mcp_tools_and_fault_simulation(tmp_path, monkeypatch):
    _isolated_env(tmp_path, monkeypatch)
    try:
        books = mcp_server.search_books(query="Clean Code")
        assert len(books) >= 1
        book_id = books[0]["book_id"]

        member = mcp_server.get_member_status("2301001")
        assert member["nim"] == "2301001"

        borrow_res = mcp_server.borrow_book("2301001", book_id)
        assert borrow_res["status"] == "BORROWED"

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        avail = mcp_server.check_room_availability(
            booking_date=tomorrow, start_hour=10, end_hour=12, attendees=4, room_id="RM-A"
        )
        assert avail["requested_room"]["room_id"] == "RM-A"

        library_service.set_fault("catalog_api", True)
        with pytest.raises(library_service.ServiceUnavailableError):
            mcp_server.search_books(query="Clean")
    finally:
        get_settings.cache_clear()


def test_agent_chat_sse_and_hitl_approval_flow(tmp_path, monkeypatch):
    _isolated_env(tmp_path, monkeypatch)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    fake_client = _make_fake_llm_client(
        [
            {
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "book_meeting_room",
                        "arguments": {
                            "nim": "2301001",
                            "room_id": "RM-A",
                            "booking_date": tomorrow,
                            "start_hour": 9,
                            "end_hour": 12,
                            "attendees": 4,
                            "purpose": "Diskusi Tugas Akhir",
                        },
                    }
                ]
            },
            {
                "content": "Permintaan booking ruang rapat melebihi 2 jam sehingga menunggu persetujuan Pustakawan."
            },
        ]
    )
    monkeypatch.setattr(agent_graph, "get_llm_client", lambda: fake_client)

    try:
        with TestClient(app) as client:
            # 1. Uji SSE stream endpoint
            res_stream = client.post(
                "/api/agent/chat/stream",
                json={"nim": "2301001", "message": "Booking RM-A besok jam 09-12 untuk 4 orang"},
            )
            assert res_stream.status_code == 200
            events = [
                json.loads(line.replace("data:", "", 1).strip())
                for line in res_stream.text.splitlines()
                if line.startswith("data:")
            ]
            event_types = {ev["type"] for ev in events}
            assert {"step", "status", "final"}.issubset(event_types)

            final_ev = next(ev["data"] for ev in events if ev["type"] == "final")
            assert final_ev["status"] == "waiting_approval"
            approval_id = final_ev["pending_approval"]["approval_id"]

            # 2. Pustakawan menyetujui HITL
            res_dec = client.post(
                f"/api/approvals/{approval_id}/decision",
                json={"approved": True, "note": "Disetujui untuk TA"},
            )
            assert res_dec.status_code == 200
            dec_data = res_dec.json()
            assert dec_data["status"] == "APPROVED"
            assert dec_data["action_result"]["status"] == "CONFIRMED"

            # 3. Toggle fault via API
            res_fault = client.post("/api/faults/catalog_api", json={"enabled": True})
            assert res_fault.status_code == 200
            assert res_fault.json()["enabled"] is True
    finally:
        get_settings.cache_clear()
