"""Local sentence-transformer embeddings (BAAI/bge-small-en-v1.5) and the Chroma client."""
import os
from functools import lru_cache

# No telemetry to outside services (hard rule: only the Gemini API is called).
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from src.config import CHROMA_DIR, EMBED_MODEL, EMBED_QUERY_PREFIX  # noqa: E402


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer
    try:  # use the cached copy without contacting Hugging Face
        return SentenceTransformer(EMBED_MODEL, device="cpu", local_files_only=True)
    except OSError:  # first run: download once
        return SentenceTransformer(EMBED_MODEL, device="cpu")


def embed_passages(texts: list[str], show_progress: bool = False) -> list[list[float]]:
    """Embed document passages (normalised, for cosine similarity)."""
    vecs = _model().encode(texts, batch_size=64, normalize_embeddings=True,
                           show_progress_bar=show_progress)
    return vecs.tolist()


def embed_query(text: str) -> list[float]:
    """Embed a search query, with the bge query instruction prefix."""
    return _model().encode(EMBED_QUERY_PREFIX + text, normalize_embeddings=True).tolist()


@lru_cache(maxsize=1)
def chroma_client():
    """Persistent Chroma client at ./chroma_db with telemetry switched off."""
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(CHROMA_DIR),
                                     settings=Settings(anonymized_telemetry=False))
