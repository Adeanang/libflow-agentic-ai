from datetime import datetime
from pathlib import Path
import re
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.config import get_settings

_PDF_FILENAME_RE = re.compile(r"^(?:LN|BKNG)-[A-Za-z0-9_-]+\.pdf$")


def _identity_meta() -> dict[str, str]:
    """Ambil identitas kampus dan Kaprodi dari Settings dengan fallback aman."""
    s = get_settings()
    return {
        "campus_name": getattr(s, "campus_name", None) or "Universitas Harkat Negeri",
        "library_name": getattr(s, "library_name", None) or "Perpustakaan Universitas Harkat Negeri",
        "kaprodi_title": getattr(s, "kaprodi_title", None) or "Ketua Program Studi",
        "kaprodi_name": getattr(s, "kaprodi_name", None) or "Dyah Apriliani, S.T., M.Kom.",
        "kaprodi_nipy": getattr(s, "kaprodi_nipy", None) or "NIPY. 09.015.225",
    }


def resolve_pdf_path(filename: str, ensure_dir: bool = False) -> Path:
    """Validasi nama file PDF (LN-*.pdf / BKNG-*.pdf) dan cegah path traversal."""
    if not filename or Path(filename).name != filename or not _PDF_FILENAME_RE.fullmatch(filename):
        raise ValueError(f"Nama file PDF tidak valid: {filename!r}")
    pdf_dir = Path(get_settings().pdf_full_dir).resolve()
    if ensure_dir:
        pdf_dir.mkdir(parents=True, exist_ok=True)
    target = (pdf_dir / Path(filename).name).resolve()
    if not target.is_relative_to(pdf_dir):
        raise ValueError(f"Akses path PDF ditolak: {filename!r}")
    return target


def _draw_document(title: str, subtitle: str, rows: list[tuple[str, str]], out_path: Path) -> Path:
    """Render dokumen PDF resmi A4 dengan kop perpustakaan, detail tabel, dan tanda tangan."""
    meta = _identity_meta()
    c = canvas.Canvas(str(out_path), pagesize=A4)
    width, height = A4
    margin = 22 * mm
    y = height - 25 * mm

    # Kop surat
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(width / 2, y, meta["campus_name"].upper())
    y -= 6 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(width / 2, y, meta["library_name"])
    y -= 4 * mm
    c.setStrokeColor(colors.HexColor("#1e293b"))
    c.setLineWidth(1.2)
    c.line(margin, y, width - margin, y)

    # Judul dokumen
    y -= 12 * mm
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(width / 2, y, title)
    y -= 5.5 * mm
    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawCentredString(width / 2, y, subtitle)
    c.setFillColor(colors.black)

    # Isi detail
    y -= 12 * mm
    label_x = margin
    value_x = margin + 45 * mm
    max_val_width = width - margin - value_x

    for label, value in rows:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(label_x, y, label)
        c.drawString(value_x - 4 * mm, y, ":")
        c.setFont("Helvetica", 10)
        wrapped = simpleSplit(str(value), "Helvetica", 10, max_val_width) or ["-"]
        for line in wrapped:
            c.drawString(value_x, y, line)
            y -= 5.5 * mm
        y -= 2 * mm

    # Catatan & tanda tangan
    y -= 8 * mm
    c.setStrokeColor(colors.HexColor("#cbd5e1"))
    c.setLineWidth(0.7)
    c.line(margin, y, width - margin, y)
    y -= 8 * mm
    c.setFont("Helvetica-Oblique", 8.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(
        margin,
        y,
        f"Dicetak otomatis oleh sistem LibFlow AI pada {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}.",
    )
    c.setFillColor(colors.black)

    sig_x = width - margin - 65 * mm
    y -= 14 * mm
    c.setFont("Helvetica", 10)
    c.drawString(sig_x, y, "Mengetahui,")
    y -= 5 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(sig_x, y, meta["kaprodi_title"])
    y -= 20 * mm
    c.drawString(sig_x, y, meta["kaprodi_name"])
    y -= 5 * mm
    c.setFont("Helvetica", 9.5)
    c.drawString(sig_x, y, meta["kaprodi_nipy"])

    c.showPage()
    c.save()
    return out_path


def generate_loan_pdf(loan_data: dict, filename: str | None = None) -> Path:
    """Buat file PDF bukti peminjaman buku (LN-*.pdf)."""
    target_name = filename or f"{loan_data['loan_id']}.pdf"
    out_path = resolve_pdf_path(target_name, ensure_dir=True)
    rows = [
        ("Nomor Pinjam", loan_data.get("loan_id", "-")),
        ("NIM Anggota", loan_data.get("nim", "-")),
        ("Nama Anggota", loan_data.get("member_name", "-")),
        ("Kode Buku", loan_data.get("book_id", "-")),
        ("Judul Buku", loan_data.get("book_title", "-")),
        ("Tanggal Pinjam", loan_data.get("loan_date", "-")),
        ("Jatuh Tempo", loan_data.get("due_date", "-")),
        ("Status", loan_data.get("status", "BORROWED")),
    ]
    return _draw_document(
        title="BUKTI PEMINJAMAN BUKU",
        subtitle="Dokumen Resmi Transaksi Peminjaman Koleksi Perpustakaan",
        rows=rows,
        out_path=out_path,
    )


def generate_booking_pdf(booking_data: dict, filename: str | None = None) -> Path:
    """Buat file PDF surat bukti booking ruang rapat (BKNG-*.pdf)."""
    target_name = filename or f"{booking_data['booking_id']}.pdf"
    out_path = resolve_pdf_path(target_name, ensure_dir=True)
    jam = f"{int(booking_data.get('start_hour', 0)):02d}:00 - {int(booking_data.get('end_hour', 0)):02d}:00 WIB"
    rows = [
        ("Nomor Booking", booking_data.get("booking_id", "-")),
        ("NIM Pemesan", booking_data.get("nim", "-")),
        ("Nama Pemesan", booking_data.get("member_name", "-")),
        ("Kode / Nama Ruang", f"{booking_data.get('room_id', '-')} ({booking_data.get('room_name', '-')})"),
        ("Tanggal Pakai", booking_data.get("booking_date", "-")),
        ("Waktu", jam),
        ("Jumlah Peserta", f"{booking_data.get('attendees', 1)} orang"),
        ("Keperluan", booking_data.get("purpose", "-")),
        ("Status", booking_data.get("status", "CONFIRMED")),
    ]
    return _draw_document(
        title="SURAT BUKTI BOOKING RUANG RAPAT",
        subtitle="Izin Penggunaan Fasilitas Ruang Rapat Perpustakaan",
        rows=rows,
        out_path=out_path,
    )
