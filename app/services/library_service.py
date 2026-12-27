from datetime import date, datetime, timedelta
import json
from pathlib import Path
import uuid
from app.db.database import get_connection
from app.services.pdf_service import generate_booking_pdf, generate_loan_pdf


class BusinessRuleError(Exception):
    """Raised when a library business rule or validation is violated."""


class ServiceUnavailableError(Exception):
    """Raised when a simulated external/internal service fault is active."""


def _rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _assert_service_up(service_name: str, db_path: Path | None = None) -> None:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT enabled, error_message FROM system_faults WHERE service_name = ?",
            (service_name,),
        ).fetchone()
        if row and row["enabled"]:
            raise ServiceUnavailableError(
                row["error_message"] or f"Layanan {service_name} sedang mengalami gangguan."
            )
    finally:
        conn.close()


def list_members(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM members ORDER BY nim").fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def get_member(nim: str, db_path: Path | None = None) -> dict | None:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM members WHERE nim = ?", (nim,)).fetchone()
        if not row:
            return None
        member = dict(row)
        cnt = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE nim = ? AND status = 'ACTIVE'",
            (nim,),
        ).fetchone()[0]
        member["active_loans_count"] = cnt
        return member
    finally:
        conn.close()


def search_books(query: str = "", category: str = "", db_path: Path | None = None) -> list[dict]:
    _assert_service_up("catalog_api", db_path)
    conn = get_connection(db_path)
    try:
        q = query.strip().lower()
        cat = category.strip().lower()
        sql = "SELECT * FROM books WHERE 1=1"
        params: list[str] = []
        if q:
            like = f"%{q}%"
            sql += " AND (LOWER(book_id) LIKE ? OR LOWER(title) LIKE ? OR LOWER(author) LIKE ? OR LOWER(category) LIKE ?)"
            params.extend([like, like, like, like])
        if cat:
            sql += " AND LOWER(category) LIKE ?"
            params.append(f"%{cat}%")
        sql += " ORDER BY book_id"
        rows = conn.execute(sql, tuple(params)).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def suggest_alternative_books(book_id: str, db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        target = conn.execute(
            "SELECT category FROM books WHERE book_id = ?", (book_id.upper(),)
        ).fetchone()
        cat = target["category"] if target else ""
        rows = conn.execute(
            """
            SELECT * FROM books
            WHERE book_id != ? AND available_copies > 0
            ORDER BY CASE WHEN category = ? THEN 0 ELSE 1 END, available_copies DESC
            LIMIT 3
            """,
            (book_id.upper(), cat),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_loans(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT l.*, m.name AS member_name, b.title AS book_title
            FROM loans l
            JOIN members m ON l.nim = m.nim
            JOIN books b ON l.book_id = b.book_id
            ORDER BY l.loan_date DESC
            """
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def borrow_book(nim: str, book_id: str, db_path: Path | None = None) -> dict:
    _assert_service_up("catalog_api", db_path)
    conn = get_connection(db_path)
    try:
        member = conn.execute("SELECT * FROM members WHERE nim = ?", (nim,)).fetchone()
        if not member:
            raise BusinessRuleError(f"Anggota NIM {nim} tidak ditemukan.")
        if not member["active"]:
            raise BusinessRuleError(f"Keanggotaan {member['name']} tidak aktif.")

        book = conn.execute(
            "SELECT * FROM books WHERE book_id = ?", (book_id.upper(),)
        ).fetchone()
        if not book:
            raise BusinessRuleError(f"Buku {book_id} tidak ditemukan.")
        if book["available_copies"] <= 0:
            raise BusinessRuleError(f"Stok buku '{book['title']}' sedang habis.")

        loan_id = f"LN-{uuid.uuid4().hex[:6].upper()}"
        loan_date = date.today().isoformat()
        due_date = (date.today() + timedelta(days=7)).isoformat()
        pdf_filename = f"{loan_id}.pdf"

        conn.execute(
            """
            INSERT INTO loans (loan_id, idempotency_key, nim, book_id, loan_date, due_date, renewed, status, pdf_filename)
            VALUES (?, ?, ?, ?, ?, ?, 0, 'ACTIVE', ?)
            """,
            (loan_id, f"borrow:{nim}:{book['book_id']}:{loan_id}", nim, book["book_id"], loan_date, due_date, pdf_filename),
        )
        conn.execute(
            "UPDATE books SET available_copies = available_copies - 1 WHERE book_id = ?",
            (book["book_id"],),
        )
        conn.commit()
        result = {
            "status": "BORROWED",
            "loan_id": loan_id,
            "nim": nim,
            "member_name": member["name"],
            "book_id": book["book_id"],
            "book_title": book["title"],
            "loan_date": loan_date,
            "due_date": due_date,
            "pdf_url": f"/pdfs/{pdf_filename}",
        }
        generate_loan_pdf(result, filename=pdf_filename)
        return result
    finally:
        conn.close()


def renew_loan(loan_id: str, db_path: Path | None = None) -> dict:
    conn = get_connection(db_path)
    try:
        loan = conn.execute(
            "SELECT * FROM loans WHERE loan_id = ?", (loan_id.upper(),)
        ).fetchone()
        if not loan:
            raise BusinessRuleError(f"Transaksi pinjam {loan_id} tidak ditemukan.")
        if loan["status"] != "ACTIVE":
            raise BusinessRuleError(f"Transaksi {loan_id} sudah tidak aktif.")
        if loan["renewed"]:
            raise BusinessRuleError(f"Transaksi {loan_id} sudah pernah diperpanjang 1 kali.")

        new_due = (date.fromisoformat(loan["due_date"]) + timedelta(days=7)).isoformat()
        conn.execute(
            "UPDATE loans SET due_date = ?, renewed = 1 WHERE loan_id = ?",
            (new_due, loan["loan_id"]),
        )
        conn.commit()
        return {
            "status": "RENEWED",
            "loan_id": loan["loan_id"],
            "new_due_date": new_due,
        }
    finally:
        conn.close()


def list_rooms(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM rooms ORDER BY room_id").fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_bookings(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT bg.*, m.name AS member_name, r.name AS room_name
            FROM bookings bg
            JOIN members m ON bg.nim = m.nim
            JOIN rooms r ON bg.room_id = r.room_id
            ORDER BY bg.booking_date, bg.start_hour
            """
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def _has_room_conflict(
    conn, room_id: str, booking_date: str, start_hour: int, end_hour: int
) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM bookings
        WHERE room_id = ? AND booking_date = ? AND status = 'CONFIRMED'
          AND NOT (end_hour <= ? OR start_hour >= ?)
        LIMIT 1
        """,
        (room_id, booking_date, start_hour, end_hour),
    ).fetchone()
    return row is not None


def check_room_availability(
    booking_date: str,
    start_hour: int,
    end_hour: int,
    attendees: int = 1,
    room_id: str | None = None,
    db_path: Path | None = None,
) -> dict:
    if end_hour <= start_hour:
        raise BusinessRuleError("Jam selesai harus lebih besar dari jam mulai.")

    conn = get_connection(db_path)
    try:
        rooms = _rows_to_dicts(conn.execute("SELECT * FROM rooms ORDER BY capacity, room_id").fetchall())
        requested_room = None
        alternative_rooms = []

        for r in rooms:
            fits = r["capacity"] >= attendees
            conflict = _has_room_conflict(conn, r["room_id"], booking_date, start_hour, end_hour)
            info = {**r, "fits_capacity": fits, "conflict": conflict}
            if room_id and r["room_id"] == room_id.upper():
                requested_room = info
            elif fits and not conflict:
                alternative_rooms.append(info)

        alternative_slots = []
        if room_id and requested_room and requested_room["conflict"]:
            duration = end_hour - start_hour
            for h in range(8, 21 - duration):
                if not _has_room_conflict(conn, requested_room["room_id"], booking_date, h, h + duration):
                    alternative_slots.append(f"{h:02d}:00-{h + duration:02d}:00")
                    if len(alternative_slots) >= 3:
                        break

        return {
            "booking_date": booking_date,
            "start_hour": start_hour,
            "end_hour": end_hour,
            "attendees": attendees,
            "requested_room": requested_room,
            "alternative_rooms": alternative_rooms,
            "alternative_slots": alternative_slots,
        }
    finally:
        conn.close()


def book_room(
    nim: str,
    room_id: str,
    booking_date: str,
    start_hour: int,
    end_hour: int,
    attendees: int,
    purpose: str,
    db_path: Path | None = None,
) -> dict:
    if end_hour <= start_hour:
        raise BusinessRuleError("Jam selesai harus lebih besar dari jam mulai.")

    conn = get_connection(db_path)
    try:
        member = conn.execute("SELECT * FROM members WHERE nim = ?", (nim,)).fetchone()
        if not member:
            raise BusinessRuleError(f"Anggota NIM {nim} tidak ditemukan.")
        room = conn.execute(
            "SELECT * FROM rooms WHERE room_id = ?", (room_id.upper(),)
        ).fetchone()
        if not room:
            raise BusinessRuleError(f"Ruang {room_id} tidak ditemukan.")
        if attendees > room["capacity"]:
            raise BusinessRuleError(
                f"Kapasitas {room['name']} hanya {room['capacity']} orang."
            )
        if _has_room_conflict(conn, room["room_id"], booking_date, start_hour, end_hour):
            raise BusinessRuleError(
                f"{room['name']} sudah terpakai pada {booking_date} {start_hour:02d}:00-{end_hour:02d}:00."
            )

        booking_id = f"BKNG-{uuid.uuid4().hex[:6].upper()}"
        pdf_filename = f"{booking_id}.pdf"
        conn.execute(
            """
            INSERT INTO bookings (
                booking_id, idempotency_key, nim, room_id, booking_date,
                start_hour, end_hour, attendees, purpose, status, pdf_filename
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)
            """,
            (
                booking_id,
                f"book:{nim}:{room['room_id']}:{booking_date}:{start_hour}:{end_hour}:{booking_id}",
                nim,
                room["room_id"],
                booking_date,
                start_hour,
                end_hour,
                attendees,
                purpose,
                pdf_filename,
            ),
        )
        conn.commit()
        result = {
            "status": "CONFIRMED",
            "booking_id": booking_id,
            "nim": nim,
            "member_name": member["name"],
            "room_id": room["room_id"],
            "room_name": room["name"],
            "booking_date": booking_date,
            "start_hour": start_hour,
            "end_hour": end_hour,
            "attendees": attendees,
            "purpose": purpose,
            "pdf_url": f"/pdfs/{pdf_filename}",
        }
        generate_booking_pdf(result, filename=pdf_filename)
        return result
    finally:
        conn.close()


def list_pending_approvals(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM pending_approvals ORDER BY created_at DESC"
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def create_pending_approval(
    thread_id: str,
    action_type: str,
    nim: str,
    summary: str,
    reason: str,
    payload: dict,
    db_path: Path | None = None,
) -> dict:
    approval_id = f"APR-{uuid.uuid4().hex[:6].upper()}"
    created_at = _now_iso()
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO pending_approvals (
                approval_id, thread_id, action_type, nim, summary, reason, payload_json, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                approval_id,
                thread_id,
                action_type,
                nim,
                summary,
                reason,
                json.dumps(payload, ensure_ascii=False),
                created_at,
            ),
        )
        conn.commit()
        return {
            "approval_id": approval_id,
            "thread_id": thread_id,
            "action_type": action_type,
            "nim": nim,
            "summary": summary,
            "reason": reason,
            "payload": payload,
            "status": "PENDING",
            "created_at": created_at,
        }
    finally:
        conn.close()


def resolve_pending_approval(
    approval_id: str,
    approved: bool,
    note: str = "",
    db_path: Path | None = None,
) -> dict:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM pending_approvals WHERE approval_id = ?", (approval_id,)
        ).fetchone()
        if not row:
            raise BusinessRuleError(f"Approval {approval_id} tidak ditemukan.")
        if row["status"] != "PENDING":
            raise BusinessRuleError(f"Approval {approval_id} sudah diproses ({row['status']}).")

        new_status = "APPROVED" if approved else "REJECTED"
        conn.execute(
            "UPDATE pending_approvals SET status = ?, decision_note = ? WHERE approval_id = ?",
            (new_status, note, approval_id),
        )
        conn.commit()

        action_result = None
        if approved:
            payload = json.loads(row["payload_json"])
            if row["action_type"] == "borrow_book":
                action_result = borrow_book(
                    nim=payload["nim"],
                    book_id=payload["book_id"],
                    db_path=db_path,
                )
            elif row["action_type"] == "book_room":
                action_result = book_room(
                    nim=payload["nim"],
                    room_id=payload["room_id"],
                    booking_date=payload["booking_date"],
                    start_hour=payload["start_hour"],
                    end_hour=payload["end_hour"],
                    attendees=payload["attendees"],
                    purpose=payload["purpose"],
                    db_path=db_path,
                )

        return {
            "approval_id": approval_id,
            "status": new_status,
            "decision_note": note,
            "action_type": row["action_type"],
            "action_result": action_result,
        }
    finally:
        conn.close()


def list_faults(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM system_faults ORDER BY service_name"
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def set_fault(service_name: str, enabled: bool, db_path: Path | None = None) -> dict:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM system_faults WHERE service_name = ?", (service_name,)
        ).fetchone()
        if not row:
            raise BusinessRuleError(f"Service fault '{service_name}' tidak ditemukan.")
        conn.execute(
            "UPDATE system_faults SET enabled = ? WHERE service_name = ?",
            (1 if enabled else 0, service_name),
        )
        conn.commit()
        return {"service_name": service_name, "enabled": enabled}
    finally:
        conn.close()


def log_audit(
    actor: str,
    event: str,
    detail: dict,
    thread_id: str | None = None,
    db_path: Path | None = None,
) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO audit_logs (thread_id, actor, event, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (thread_id, actor, event, json.dumps(detail, ensure_ascii=False), _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def list_audit_logs(limit: int = 25, db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY log_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            try:
                d["detail"] = json.loads(d.pop("detail_json", "{}"))
            except json.JSONDecodeError:
                d["detail"] = {}
            items.append(d)
        return items
    finally:
        conn.close()


def get_thread_messages(
    thread_id: str, limit: int = 16, db_path: Path | None = None
) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM (
                SELECT msg_id, role, content, created_at
                FROM chat_messages
                WHERE thread_id = ?
                ORDER BY msg_id DESC
                LIMIT ?
            ) sub
            ORDER BY msg_id ASC
            """,
            (thread_id, limit),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def save_thread_message(
    thread_id: str,
    nim: str,
    role: str,
    content: str,
    db_path: Path | None = None,
) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO chat_messages (thread_id, nim, role, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (thread_id, nim, role, content, _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
