from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db.seed import seed_db
from app.services import library_service

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.pdf_full_dir.mkdir(parents=True, exist_ok=True)
    seed_db()
    yield


app = FastAPI(
    title="LibFlow AI — Perpustakaan Universitas Harkat Negeri",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
settings.pdf_full_dir.mkdir(parents=True, exist_ok=True)
WEB_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
app.mount("/pdfs", StaticFiles(directory=str(settings.pdf_full_dir)), name="pdfs")


@app.get("/")
def serve_index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/meta")
def get_meta():
    s = get_settings()
    return {
        "campus_name": s.campus_name,
        "library_name": s.library_name,
        "model": s.deepseek_model,
        "endpoint": s.sumopod_base_url,
        "max_steps": s.max_agent_steps,
        "max_room_duration_hours": s.max_room_duration_hours,
        "langfuse_enabled": s.langfuse_enabled,
    }


def _is_fault_on(service_name: str) -> bool:
    for f in library_service.list_faults():
        if f["service_name"] == service_name:
            return bool(f["enabled"])
    return False


@app.get("/api/state")
def get_dashboard_state():
    return {
        "members": library_service.list_members(),
        "books": library_service.search_books() if not _is_fault_on("catalog_api") else [],
        "catalog_fault": _is_fault_on("catalog_api"),
        "loans": library_service.list_loans(),
        "rooms": library_service.list_rooms(),
        "bookings": library_service.list_bookings(),
        "approvals": library_service.list_pending_approvals(),
        "faults": library_service.list_faults(),
        "audit_logs": library_service.list_audit_logs(limit=25),
    }


@app.post("/api/reset-demo")
def reset_demo():
    s = get_settings()
    if s.db_full_path.exists():
        s.db_full_path.unlink()
    seed_db()
    return {"status": "ok", "message": "Database demo berhasil direset ke kondisi awal."}


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:app", host=s.app_host, port=s.app_port, reload=True)
