"""Embed the documents in data/documents and load them into Postgres.

    python data/load_documents.py            # load into NEON_CONNECT
    python data/load_documents.py --check    # validate the files, touch no database

Load the catalog first (data/load_db.py): manuals are linked to its models. Needs
the pgvector extension. Each document is replaced as a whole, all in one
transaction, so re-running never leaves duplicates or a half-loaded set.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import psycopg
import yaml
from dotenv import load_dotenv

DATA = Path(__file__).resolve().parent
ROOT = DATA.parent
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from doc_tools import APPLIANCE_TYPES, code_key
from embeddings import embed_documents

# Load order. lookup_error_code returns matches in this order, so a model's own manual comes first.
KINDS = ["manual", "error_codes", "repair_guide"]
CATALOG_TABLES = ["brands", "models", "diagram_sets", "diagrams", "hotspots", "parts", "retailer_listings"]


def read_documents() -> list[dict]:
    """Parse and validate every file, so a typo fails before the database is touched."""
    documents = []
    for path in sorted((DATA / "documents").glob("*.yaml")):
        raw = path.read_bytes()
        doc = {**yaml.safe_load(raw), "file": path.name, "sha256": hashlib.sha256(raw).hexdigest()}
        assert doc["appliance_type"] in APPLIANCE_TYPES, f"{path.name}: unknown appliance_type"
        assert doc["chunks"], f"{path.name}: no chunks"
        assert all(c["section"] and c["text"] for c in doc["chunks"]), f"{path.name}: empty chunk"
        keys = [_key(c) for c in doc["codes"]]
        assert len(keys) == len(set(keys)), f"{path.name}: duplicate codes"
        documents.append(doc)
    documents.sort(key=lambda d: KINDS.index(d["kind"]))
    urls = [d["url"] for d in documents]
    assert len(urls) == len(set(urls)), "two documents share a URL"
    return documents


def _key(code: dict) -> str:
    # An alias is a look-alike misreading of the same code, such as 'H20' for 'H2O'.
    return code_key(str(code.get("alias") or code["code"]))


def _counts(cur) -> dict[str, int]:
    return {t: cur.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in CATALOG_TABLES}


def _load(cur, doc: dict) -> None:
    brand_id = None
    if doc["brand"]:
        brand_id = cur.execute("SELECT id FROM brands WHERE name = %s", (doc["brand"],)).fetchone()[0]
    cur.execute("DELETE FROM documents WHERE source_url = %s", (doc["url"],))
    doc_id = cur.execute(
        "INSERT INTO documents (kind, title, brand_id, appliance_type, source_url, sha256) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (doc["kind"], doc["title"], brand_id, doc["appliance_type"], doc["url"], doc["sha256"])).fetchone()[0]
    for number in doc["models"]:
        row = cur.execute("SELECT id FROM models WHERE model_number = %s AND brand_id = %s",
                          (number, brand_id)).fetchone()
        assert row, f"{doc['brand']} {number} is not in the models table"
        cur.execute("INSERT INTO document_models VALUES (%s, %s)", (doc_id, row[0]))

    # The heading is embedded with the text, because it is often the best clue. Guides
    # also get their title: steps like "Raise the top panel" recur across guides.
    title = doc["title"] + "\n" if doc["kind"] == "repair_guide" else ""
    vectors = embed_documents([f"{title}{c['section']}\n{c['text']}" for c in doc["chunks"]])
    cur.executemany(
        "INSERT INTO doc_chunks (document_id, position, section, page, text, embedding) "
        "VALUES (%s, %s, %s, %s, %s, %s::vector)",
        [(doc_id, i, c["section"], c["page"], c["text"], v)
         for i, (c, v) in enumerate(zip(doc["chunks"], vectors))])
    cur.executemany(
        "INSERT INTO error_codes (document_id, code, code_key, meaning, checks, components, page) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        [(doc_id, c["code"], _key(c), c["meaning"], c["checks"], c["components"], c["page"])
         for c in doc["codes"]])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", default=os.environ.get("NEON_CONNECT"))
    parser.add_argument("--check", action="store_true", help="only validate the files")
    args = parser.parse_args()

    documents = read_documents()
    for d in documents:
        print(f"{d['title'][:62]:<64}{len(d['chunks']):>3} chunks{len(d['codes']):>4} codes{len(d['models']):>3} models")
    if args.check:
        return 0
    if not args.database_url:
        print("error: set NEON_CONNECT or pass --database-url", file=sys.stderr)
        return 1

    with psycopg.connect(args.database_url) as conn, conn.cursor() as cur:
        before = _counts(cur)
        cur.execute((DATA / "rag_schema.sql").read_text())
        for doc in documents:
            _load(cur, doc)
        after = _counts(cur)
        assert before == after, f"catalog tables changed: {before} -> {after}"
    print(f"\nloaded {len(documents)} documents; catalog tables unchanged: {after}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
