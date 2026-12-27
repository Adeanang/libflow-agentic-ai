# LibFlow Agentic AI (`libflow-ai`)

Sistem asisten perpustakaan kampus otonom untuk layanan **peminjaman buku** dan **booking ruang rapat** berbasis FastAPI, MCP, LangGraph, Guardrail HITL (Human-in-the-Loop), SSE streaming, dan generasi dokumen PDF ReportLab (Universitas Harkat Negeri).

Repositori: `Adeanang/libflow-agentic-ai`

---

## Ringkasan Fitur per Praktikum

### Praktikum 1 — Fondasi Aplikasi & Basis Data
- Backend **FastAPI** ([`app/main.py`](app/main.py)) dan antarmuka web statis ([`app/web/index.html`](app/web/index.html), [`app/web/app.js`](app/web/app.js)).
- Konfigurasi terpusat berbasis `pydantic-settings` ([`app/config.py`](app/config.py)).
- Skema **SQLite** & data awal (*seed*) untuk anggota, buku, peminjaman, ruang rapat, booking, antrian approval, fault simulasi, dan audit log ([`app/db/database.py`](app/db/database.py), [`app/db/seed.py`](app/db/seed.py)).
- Layanan inti perpustakaan ([`app/services/library_service.py`](app/services/library_service.py)) dan pengujian awal di [`tests/test_praktikum1.py`](tests/test_praktikum1.py).

### Praktikum 2 — MCP, LangGraph, Guardrail HITL & Observability
- **MCP Server** ([`app/mcp_server/server.py`](app/mcp_server/server.py)) dan orkestrasi agen **LangGraph** ([`app/agent/graph.py`](app/agent/graph.py), [`app/agent/state.py`](app/agent/state.py), [`app/agent/schemas.py`](app/agent/schemas.py)).
- Klien LLM **DeepSeek / SumoPod** ([`app/agent/llm.py`](app/agent/llm.py)) dengan dukungan tracing ([`app/observability/tracer.py`](app/observability/tracer.py)).
- **Guardrail & HITL** ([`app/agent/guardrails.py`](app/agent/guardrails.py)) untuk eskalasi ke Pustakawan saat anggota memiliki denda, melebihi kuota buku, atau booking > 2 jam.
- **SSE Streaming** (`POST /api/agent/chat/stream`) untuk langkah kerja agen secara langsung dan **Fault Toggle** (`POST /api/faults/{service_name}`) untuk simulasi gangguan layanan.
- Pengujian di [`tests/test_praktikum2.py`](tests/test_praktikum2.py).

### Praktikum 3 — Generasi PDF ReportLab, Kebijakan & Audit Log
- Generator **PDF ReportLab** ([`app/services/pdf_service.py`](app/services/pdf_service.py)) untuk bukti peminjaman buku (`LN-*.pdf`) dan surat bukti booking ruang rapat (`BKNG-*.pdf`) lengkap dengan identitas kampus & Kaprodi.
- Endpoint dinamis `GET /pdfs/{filename}` dengan validasi nama file dan proteksi *path traversal*.
- Dokumen kebijakan Markdown di [`data/policy/`](data/policy/) (`kebijakan-peminjaman-buku.md` dan `kebijakan-ruang-rapat.md`) dengan fallback aman `DEFAULT_POLICIES` pada [`PolicyRetriever`](app/agent/retriever.py).
- Panel **Audit Log Sistem** di Control Tower serta tautan unduh PDF di balasan chat SSE dan daftar booking.
- Pengujian terisolasi di [`tests/test_praktikum3.py`](tests/test_praktikum3.py).

---

## Setup & Menjalankan Lokal (CMD)

1. **Salin file environment** (lalu isi `SUMOPOD_API_KEY` dan konfigurasi LLM bila ingin menguji chat dengan model asli):
   ```cmd
   copy .env.example .env
   ```

2. **Jalankan pengujian offline** (tanpa memanggil API LLM asli):
   ```cmd
   .\.venv\Scripts\python.exe -m pytest -v
   ```

3. **Jalankan server lokal**:
   ```cmd
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
   Buka browser ke `http://127.0.0.1:8000`.

4. **Alur uji singkat di UI**:
   - **Chat & SSE**: Kirim permintaan pinjam buku atau booking ruang rapat di tab Chat dan amati langkah kerja agen secara *streaming*.
   - **Approval HITL**: Uji permintaan yang memicu persetujuan (misal anggota berdenda atau booking > 2 jam), lalu setujui/tolak di tab Control Tower.
   - **Fault Toggle**: Aktifkan/matikan simulasi gangguan layanan (`catalog_api`) di Control Tower.
   - **Unduh PDF**: Klik tautan `/pdfs/{filename}` pada balasan chat atau tabel booking untuk mengunduh bukti `LN-*.pdf` / `BKNG-*.pdf`.
   - **Audit Log**: Periksa riwayat aktivitas agen, approval, dan toggle fault pada panel **Audit Log Sistem** di Control Tower.

---

## Catatan

- Folder referensi `ref-libflow/`, lingkungan virtual `.venv/`, berkas database `*.db`, serta artefak cache/build (`__pycache__/`, `.pytest_cache/`, `*.egg-info/`, `output/`) dikecualikan dari repositori melalui `.gitignore`.
- **Video Demo (Opsional)**: Tidak wajib dikirim apabila rubrik penilaian hanya meminta tautan repositori GitHub. Tambahkan tautan video demo di sini jika diperlukan.
