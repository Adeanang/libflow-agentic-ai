import re
from app.config import get_settings

DEFAULT_POLICIES = [
    {
        "source": "kebijakan-peminjaman-buku.md",
        "text": (
            "Kebijakan Peminjaman Buku Perpustakaan Universitas Harkat Negeri: "
            "Maksimal 3 buku aktif per mahasiswa, durasi pinjam 7 hari, dapat diperpanjang 1 kali (7 hari). "
            "Anggota dengan tunggakan denda atau kuota penuh wajib persetujuan Pustakawan (HITL)."
        ),
    },
    {
        "source": "kebijakan-ruang-rapat.md",
        "text": (
            "Kebijakan Booking Ruang Rapat Perpustakaan Universitas Harkat Negeri: "
            "Jam operasional 08:00-20:00. Booking otomatis maksimal 2 jam untuk anggota tanpa denda. "
            "Durasi > 2 jam atau anggota dengan denda wajib persetujuan Pustakawan (HITL)."
        ),
    },
]


class PolicyRetriever:
    """Retriever kebijakan ringan berbasis keyword dari data/policy atau fallback bawaan."""

    def _load_docs(self) -> list[dict[str, str]]:
        policy_dir = get_settings().policy_dir
        if policy_dir.exists():
            docs = []
            for p in sorted(policy_dir.glob("*.md")):
                docs.append({"source": p.name, "text": p.read_text(encoding="utf-8")})
            if docs:
                return docs
        return DEFAULT_POLICIES

    def search(self, query: str, top_k: int = 3) -> list[dict[str, str]]:
        docs = self._load_docs()
        tokens = set(re.findall(r"\w+", query.lower()))
        scored = []
        for d in docs:
            doc_tokens = set(re.findall(r"\w+", d["text"].lower()))
            score = len(tokens & doc_tokens)
            scored.append((score, d))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [d for _, d in scored[:top_k]]
