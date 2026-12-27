import json
from pathlib import Path
from app.db.database import get_connection


def _rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def list_members(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM members ORDER BY nim").fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def search_books(query: str = "", db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        q = query.strip().lower()
        if not q:
            rows = conn.execute("SELECT * FROM books ORDER BY book_id").fetchall()
        else:
            like = f"%{q}%"
            rows = conn.execute(
                """
                SELECT * FROM books
                WHERE LOWER(title) LIKE ? OR LOWER(author) LIKE ? OR LOWER(category) LIKE ?
                ORDER BY book_id
                """,
                (like, like, like),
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


def list_pending_approvals(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM pending_approvals ORDER BY created_at DESC"
        ).fetchall()
        return _rows_to_dicts(rows)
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
