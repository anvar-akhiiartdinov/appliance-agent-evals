"""Local embeddings for document search, shared by the tools and the corpus loader.

Both sides must use the same model and settings, or the vectors can't be compared.
"""

from functools import lru_cache

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384  # must match doc_chunks.embedding

# bge is trained with this prefix on questions only, never on the documents.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _model():
    # Imported here because loading torch takes seconds, and most tool calls don't need it.
    from sentence_transformers import SentenceTransformer
    try:
        return SentenceTransformer(EMBED_MODEL, local_files_only=True)
    except OSError:  # first run: not downloaded yet
        return SentenceTransformer(EMBED_MODEL)


def _to_pgvector(vector) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vector) + "]"


def embed_query(text: str) -> str:
    """Embed a question, as a pgvector literal to use with ::vector."""
    return _to_pgvector(_model().encode(QUERY_PREFIX + text, normalize_embeddings=True))


def embed_documents(texts: list[str]) -> list[str]:
    return [_to_pgvector(v) for v in _model().encode(texts, normalize_embeddings=True)]
