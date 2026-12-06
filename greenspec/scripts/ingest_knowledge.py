"""Ingest the agent's knowledge base into Qdrant.

    uv run python greenspec/scripts/ingest_knowledge.py

Knowledge = the paper "How Hungry is AI?" (Jegham et al., arXiv 2505.09598v6, CC BY 4.0)
and the dataset's data dictionary. The paper is not committed: it is downloaded from
arXiv into knowledge/ the first time this runs. Documents already ingested are skipped,
so running it twice is safe. The API calls `ensure_knowledge()` when the agent starts.
"""

from __future__ import annotations

import os
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402

PAPER_URL = "https://arxiv.org/pdf/2505.09598v6"
PAPER_FILE = "how_hungry_is_ai_2505.09598v6.pdf"
DATA_DICTIONARY = Path(config.DATA_DIR) / "data_dictionary.md"


def knowledge_dir() -> Path:
    path = Path(config.KNOWLEDGE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_paper(download: bool = True, timeout: int = 60) -> Path | None:
    """Return the local paper PDF, downloading it from arXiv if missing and allowed."""
    path = knowledge_dir() / PAPER_FILE
    if path.exists() and path.stat().st_size > 0:
        return path
    if not download:
        print(f"Paper not found at {path} and download disabled.")
        return None
    print(f"Downloading the paper from {PAPER_URL} ...")
    tmp = path.with_suffix(".part")
    try:
        req = urllib.request.Request(PAPER_URL, headers={"User-Agent": "greenspec-ingest/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
            shutil.copyfileobj(resp, f)
        if tmp.read_bytes()[:4] != b"%PDF":
            raise ValueError("the download is not a PDF")
        tmp.replace(path)
        print(f"✓ Saved {path}")
        return path
    except Exception as e:
        tmp.unlink(missing_ok=True)
        print(f"Warning: could not download the paper: {e}")
        return None


def copy_data_dictionary() -> Path | None:
    """Copy greenspec/data/data_dictionary.md (written by prepare.py) into knowledge/."""
    if not DATA_DICTIONARY.exists():
        print(f"Data dictionary not found at {DATA_DICTIONARY} (run prepare.py); skipping it.")
        return None
    target = knowledge_dir() / DATA_DICTIONARY.name
    if not target.exists() or target.read_bytes() != DATA_DICTIONARY.read_bytes():
        shutil.copyfile(DATA_DICTIONARY, target)  # only when it changed (read-only installs)
    return target


def knowledge_files(download: bool = True) -> list[Path]:
    ensure_paper(download=download)
    copy_data_dictionary()
    return sorted(p for p in knowledge_dir().iterdir() if p.suffix.lower() in (".pdf", ".md")
                  and p.name.lower() != "readme.md")


def ensure_knowledge(rag_system, download: bool = True) -> tuple[int, int]:
    """Ingest every knowledge file not yet in the store. Returns (added, skipped)."""
    from core.document_manager import DocumentManager

    files = knowledge_files(download=download)
    if not files:
        print("No knowledge files to ingest.")
        return 0, 0
    manager = DocumentManager(rag_system)
    for path in files:  # an edited note (methodology.md, data_dictionary.md) is indexed again
        if manager.is_stale(path):
            print(f"Re-indexing {path.name} (changed since it was ingested).")
            manager.remove_document(path)
    added, skipped = manager.add_documents([str(p) for p in files])
    print(f"✓ Knowledge base: {added} added, {skipped} already there or failed.")
    return added, skipped


def main() -> int:
    from core.rag_system import RAGSystem

    # The RAG code prints "✓"; a Windows console (cp1252) cannot encode it.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    rag = RAGSystem()
    rag.vector_db.create_collection(rag.collection_name)
    download = os.environ.get("GREENSPEC_DOWNLOAD_PAPER", "true").lower() != "false"
    ensure_knowledge(rag, download=download)
    return 0


if __name__ == "__main__":
    sys.exit(main())
