"""Document tools: manual search, error-code lookup and repair-guide search.

Schema: data/rag_schema.sql
    documents -> doc_chunks, error_codes; document_models links documents to models.

Search is hybrid: chunks are ranked by embedding similarity and by keyword, and the
two rankings are merged. Error codes are never searched by similarity, because
'F5 E2' and 'F5 E3' embed almost the same; they are matched exactly on code_key().

Every result carries the document title, page and URL so the answer can cite them.
"""

import re

from embeddings import embed_query
from postgres_tools import ToolInputError, _resolve_model

TOP_K = 5
RRF_K = 60  # usual constant for reciprocal rank fusion; damps the lead of rank 1

# Keywords break ties and catch exact terms ('FLOW SENSE'). At full weight they hurt:
# common words such as 'spin' pulled weak matches above the right chunk.
KEYWORD_WEIGHT = 0.1

# Drops only clearly unrelated questions. Related and unrelated ones overlap between
# about 0.55 and 0.65, so the agent still has to judge whether a chunk answers.
MIN_SIMILARITY = 0.5

APPLIANCE_TYPES = ("washer", "dryer", "dishwasher")


# --------------------------------------------------------------------------- SQL

MODEL_DOCUMENTS_SQL = """
SELECT d.id, d.title, d.kind
FROM documents d
JOIN document_models dm ON dm.document_id = d.id
WHERE dm.model_id = %(model_id)s
ORDER BY d.id
"""

GUIDE_DOCUMENTS_SQL = """
SELECT id, title, kind
FROM documents
WHERE kind = 'repair_guide' AND appliance_type = %(appliance_type)s
ORDER BY id
"""

GUIDE_CHUNKS_SQL = """
SELECT section, text
FROM doc_chunks
WHERE document_id = %(document_id)s
ORDER BY position
"""

# Ranks every chunk of the given documents both ways. keyword_rank is NULL for
# chunks that share no word with the question.
RANK_CHUNKS_SQL = """
WITH scored AS (
    SELECT c.id, c.document_id, c.section, c.page, c.text,
           1 - (c.embedding <=> %(embedding)s::vector) AS similarity,
           CASE WHEN c.tsv @@ to_tsquery('english', %(keywords)s)
                THEN ts_rank_cd(c.tsv, to_tsquery('english', %(keywords)s), 1) END AS keyword_score
    FROM doc_chunks c
    WHERE c.document_id = ANY(%(document_ids)s)
)
SELECT s.id AS chunk_id, s.document_id, d.title AS document, d.source_url, s.section, s.page, s.text, s.similarity,
       rank() OVER (ORDER BY s.similarity DESC) AS vector_rank,
       CASE WHEN s.keyword_score IS NOT NULL
            THEN rank() OVER (ORDER BY s.keyword_score DESC NULLS LAST) END AS keyword_rank
FROM scored s
JOIN documents d ON d.id = s.document_id
"""

ERROR_CODES_SQL = """
SELECT e.code, e.code_key, e.meaning, e.checks, e.components, e.page, d.title AS document, d.source_url
FROM error_codes e
JOIN documents d ON d.id = e.document_id
WHERE e.document_id = ANY(%(document_ids)s)
ORDER BY e.id
"""


# --------------------------------------------------------------------------- helpers

def code_key(code: str) -> str:
    """'f5 e2', 'F5E2' and 'F05 E02' -> 'F5E2'. The loader stores codes in the same form."""
    key = re.sub(r"[^A-Z0-9]", "", code.upper())
    return re.sub(r"(?<=[A-Z])0+(?=[0-9])", "", key)


def _keywords(question: str) -> str | None:
    """OR the words together: a whole question ANDed would match almost nothing."""
    words = dict.fromkeys(re.findall(r"[a-z0-9]+", question.lower()))
    return " | ".join(words) or None


def merge_rankings(rows: list[dict], top_k: int = TOP_K) -> list[dict]:
    """Order rows by weighted reciprocal rank fusion of vector_rank and keyword_rank."""
    def score(row):
        keyword = KEYWORD_WEIGHT / (RRF_K + row["keyword_rank"]) if row["keyword_rank"] else 0
        return 1 / (RRF_K + row["vector_rank"]) + keyword
    return sorted(rows, key=score, reverse=True)[:top_k]


def _ranked_chunks(conn, question: str, documents: list[dict]) -> list[dict]:
    """The top chunks, best first, or [] when nothing is related to the question."""
    rows = conn.execute(RANK_CHUNKS_SQL, {
        "embedding": embed_query(question),
        "keywords": _keywords(question),
        "document_ids": [d["id"] for d in documents],
    }).fetchall()
    if not rows or max(r["similarity"] for r in rows) < MIN_SIMILARITY:
        return []
    return merge_rankings(rows)


def _no_match(documents: list[dict]) -> dict:
    return {"status": "no_match", "documents_searched": [d["title"] for d in documents]}


def _model_documents(conn, model_number: str, brand: str | None) -> tuple[dict | None, list[dict], dict | None]:
    """Return (model, documents, None), or (None, [], result to send back)."""
    model, early = _resolve_model(conn, model_number, brand)
    if early:
        return None, [], early
    documents = conn.execute(MODEL_DOCUMENTS_SQL, {"model_id": model["model_id"]}).fetchall()
    if not documents:
        return None, [], {"status": "no_manual", "model": model}
    return model, documents, None


# --------------------------------------------------------------------------- tools

def search_manual(conn, model_number: str, question: str, brand: str | None = None) -> dict:
    if not question.strip():
        raise ToolInputError("question is empty.")
    model, documents, early = _model_documents(conn, model_number, brand)
    if early:
        return early
    chunks = _ranked_chunks(conn, question, documents)
    if not chunks:
        return {"model": model, **_no_match(documents)}
    keep = ("chunk_id", "document", "section", "page", "source_url", "text")
    return {"model": model, "status": "found", "chunks": [{k: c[k] for k in keep} for c in chunks]}


def lookup_error_code(conn, model_number: str, code: str, brand: str | None = None) -> dict:
    key = code_key(code)
    if not key:
        raise ToolInputError("code has no letters or digits.")
    model, documents, early = _model_documents(conn, model_number, brand)
    if early:
        return early
    rows = conn.execute(ERROR_CODES_SQL, {"document_ids": [d["id"] for d in documents]}).fetchall()
    if not rows:
        return {"status": "no_codes_listed", "model": model, "documents_searched": [d["title"] for d in documents]}
    matches = [{k: v for k, v in r.items() if k != "code_key"} for r in rows if r["code_key"] == key]
    if not matches:
        return {"status": "code_not_found", "model": model, "code": code,
                "known_codes": list(dict.fromkeys(r["code"] for r in rows))}
    return {"status": "found", "model": model, "matches": matches}


def search_repair_guides(conn, appliance_type: str, task: str) -> dict:
    """Return the best guide whole and in order: its top chunks alone would be a repair with steps missing."""
    if appliance_type not in APPLIANCE_TYPES:
        raise ToolInputError(f"appliance_type must be one of {', '.join(APPLIANCE_TYPES)}.")
    if not task.strip():
        raise ToolInputError("task is empty.")
    documents = conn.execute(GUIDE_DOCUMENTS_SQL, {"appliance_type": appliance_type}).fetchall()
    if not documents:
        return {"status": "no_guides", "appliance_type": appliance_type}
    chunks = _ranked_chunks(conn, task, documents)
    if not chunks:
        return {"appliance_type": appliance_type, **_no_match(documents)}
    best = chunks[0]
    return {
        "appliance_type": appliance_type,
        "status": "found",
        "guide": {
            "document": best["document"],
            "source_url": best["source_url"],
            "sections": conn.execute(GUIDE_CHUNKS_SQL, {"document_id": best["document_id"]}).fetchall(),
        },
        "other_guides": [t for t in dict.fromkeys(c["document"] for c in chunks) if t != best["document"]],
    }


DOC_HANDLERS = {
    "search_manual": search_manual,
    "lookup_error_code": lookup_error_code,
    "search_repair_guides": search_repair_guides,
}
