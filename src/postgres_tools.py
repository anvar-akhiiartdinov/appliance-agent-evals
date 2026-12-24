"""SQL implementations of the Postgres tools in postgres_tool_definitions.py.

Schema: data/schema.sql
    brands -> models -> diagram_sets -> diagrams -> hotspots -> parts -> retailer_listings
    parts.superseded_by_part_id points at the replacement part.

Entry point for the agent loop:

    conn = connect_neon()
    content, is_error = run_tool(conn, block.name, block.input)
    -> {"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": is_error}

Every result carries record IDs (model_id, diagram_id, hotspot_id, listing_id)
so the answer can cite where each part number and price came from.
"""

import json
import os
import re
from datetime import datetime
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

SEARCH_LIMIT = 10
CHAIN_MAX_DEPTH = 10

# Repair words -> catalog words.
SYNONYMS = {
    "pump": ["drain pump", "pump"],
    "lid switch": ["lid lock", "lid switch"],
    "door switch": ["door lock", "lid lock", "door switch"],
    "door lock": ["door lock", "lid lock"],
    "control board": ["control board", "main control", "main board", "electronic control", "pcb", "machine control"],
    "board": ["control board", "main control", "board"],
    "pcb": ["control board", "main board", "pcb"],
    "modem": ["control board", "wifi module"],
    "display": ["display", "user interface", "control board"],
    "suspension": ["suspension rod", "spring", "damper", "shock absorber"],
    "shocks": ["suspension rod", "shock absorber", "damper"],
    "inlet valve": ["water inlet valve", "inlet valve", "water valve"],
    "water valve": ["water inlet valve", "water valve"],
    "flowmeter": ["flow meter", "water valve"],
    "agitator": ["washplate", "agitator", "impeller"],
    "impeller": ["washplate", "impeller", "agitator"],
    "speed sensor": ["speed sensor", "hall sensor"],
    "belt": ["drive belt", "drum belt", "belt"],
    "thermistor": ["thermistor", "temperature sensor"],
    "wiring": ["wire harness", "wiring harness"],
    "wire": ["wire harness"],
    "icemaker": ["ice maker"],
    "condensor": ["condenser"],
    "fuse": ["thermal fuse", "fuse"],
    "pantry": ["deli drawer", "pantry drawer"],
    "crisper": ["crisper drawer", "crisper"],
    "door gasket": ["door gasket", "door boot", "door seal", "tub gasket"],
    "door boot": ["door boot", "door gasket", "door seal"],
    "door seal": ["door seal", "door gasket", "door boot"],
}

# Single words too common to rank on by themselves.
STOPWORDS = {
    "the", "and", "for", "not", "won't", "wont", "doesn't", "isnt", "isn't", "with",
    "my", "is", "it", "on", "off", "of", "in", "to", "a", "an", "no", "part", "parts",
}

# Pattern weights: the user's whole phrase > a synonym phrase > a single word.
WEIGHT_PHRASE, WEIGHT_SYNONYM, WEIGHT_WORD = 3, 2, 1


class ToolInputError(ValueError):
    """Bad tool input. Sent back to Claude with is_error=True so it can retry."""


# --------------------------------------------------------------------------- SQL

FIND_MODEL_SQL = """
SELECT m.id AS model_id, b.name::text AS brand, m.model_number::text AS model_number
FROM models m
JOIN brands b ON b.id = m.brand_id
WHERE upper(regexp_replace(m.model_number::text, '[^A-Za-z0-9]', '', 'g')) = %(model_key)s
  AND (%(brand)s::text IS NULL OR b.name = %(brand)s::citext)
ORDER BY b.name, m.id
"""

LIST_DIAGRAMS_SQL = """
SELECT d.id AS diagram_id, d.diagram_set_id, d.title
FROM diagrams d
JOIN diagram_sets ds ON ds.id = d.diagram_set_id
WHERE ds.model_id = %(model_id)s
ORDER BY d.id
"""

DIAGRAM_SQL = """
SELECT d.id AS diagram_id, d.title, ds.model_id, m.model_number::text AS model_number, b.name::text AS brand
FROM diagrams d
JOIN diagram_sets ds ON ds.id = d.diagram_set_id
JOIN models m ON m.id = ds.model_id
JOIN brands b ON b.id = m.brand_id
WHERE d.id = %(diagram_id)s
"""

PARTS_ON_DIAGRAM_SQL = """
SELECT h.id AS hotspot_id, h.callout_number, p.part_number, p.description
FROM hotspots h
JOIN parts p ON p.id = h.part_id
WHERE h.diagram_id = %(diagram_id)s
  AND (%(callout)s::text IS NULL OR upper(h.callout_number) = upper(%(callout)s::text))
ORDER BY NULLIF(regexp_replace(h.callout_number, '[^0-9]', '', 'g'), '')::int NULLS LAST,
         h.callout_number
"""

# Follows superseded_by forward from the asked-for part. depth 0 is the part itself,
# the highest depth is the current orderable part. `path` stops cycles.
PART_CHAIN_SQL = """
WITH RECURSIVE chain AS (
    SELECT p.id, p.part_number, p.description, p.superseded_by_part_id,
           0 AS depth, ARRAY[p.id] AS path
    FROM parts p
    WHERE upper(p.part_number) = upper(%(part_number)s)
  UNION ALL
    SELECT n.id, n.part_number, n.description, n.superseded_by_part_id,
           c.depth + 1, c.path || n.id
    FROM chain c
    JOIN parts n ON n.id = c.superseded_by_part_id
    WHERE NOT n.id = ANY(c.path) AND c.depth < %(max_depth)s
)
SELECT c.depth, c.id AS part_id, c.part_number, c.description,
       rl.id AS listing_id, rl.retailer, rl.price, rl.availability_status,
       rl.listing_url, rl.scraped_at
FROM chain c
LEFT JOIN retailer_listings rl ON rl.part_id = c.id
ORDER BY c.depth, rl.retailer
"""

# Older part numbers that were superseded by this one.
PART_REPLACES_SQL = """
SELECT old.part_number
FROM parts old
WHERE old.superseded_by_part_id = %(part_id)s
ORDER BY old.part_number
"""

# Parts on the model's diagrams whose description contains any search pattern,
# ranked by total weight of the patterns that matched. A part on several diagrams
# is reported once, at its first diagram and callout.
SEARCH_PARTS_SQL = """
WITH model_parts AS (
    SELECT DISTINCT ON (p.id)
           p.id, p.part_number, p.description,
           h.id AS hotspot_id, h.diagram_id, d.title AS diagram_title, h.callout_number
    FROM diagram_sets ds
    JOIN diagrams d ON d.diagram_set_id = ds.id
    JOIN hotspots h ON h.diagram_id = d.id
    JOIN parts p ON p.id = h.part_id
    WHERE ds.model_id = %(model_id)s
    ORDER BY p.id, h.diagram_id, h.callout_number
),
terms AS (
    SELECT * FROM unnest(%(patterns)s::text[], %(weights)s::int[]) AS t(pattern, weight)
)
SELECT mp.part_number, mp.description, mp.hotspot_id, mp.diagram_id, mp.diagram_title,
       mp.callout_number,
       sum(t.weight) AS score,
       array_agg(t.pattern ORDER BY t.weight DESC, t.pattern) AS matched_terms
FROM model_parts mp
JOIN terms t ON mp.description ILIKE '%%' || t.pattern || '%%'
GROUP BY mp.part_number, mp.description, mp.hotspot_id, mp.diagram_id, mp.diagram_title,
         mp.callout_number
ORDER BY score DESC, mp.part_number
LIMIT %(limit)s
"""


# --------------------------------------------------------------------------- helpers

def _model_key(model_number: str) -> str:
    """'nvw-4510sw0 ' -> 'NVW4510SW0', matching the SQL normalization."""
    key = re.sub(r"[^A-Za-z0-9]", "", model_number).upper()
    if not key:
        raise ToolInputError("model_number is empty after removing punctuation.")
    return key


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _resolve_model(conn, model_number: str, brand: str | None) -> tuple[dict | None, dict | None]:
    """Return (model, None) for exactly one match, else (None, result to send back)."""
    rows = conn.execute(
        FIND_MODEL_SQL, {"model_key": _model_key(model_number), "brand": _clean(brand)}
    ).fetchall()
    if not rows:
        return None, {"status": "not_found", "model_number": model_number, "brand": brand}
    if len(rows) > 1:
        return None, {
            "status": "ambiguous",
            "message": "This model number belongs to more than one brand. Ask the user which brand.",
            "matches": rows,
        }
    return rows[0], None


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


def _search_patterns(repair_terms: str) -> dict[str, int]:
    """Expand the user's words into ILIKE patterns with weights."""
    phrase = " ".join(repair_terms.lower().split())
    patterns: dict[str, int] = {}

    def add(pattern: str, weight: int) -> None:
        patterns[pattern] = max(weight, patterns.get(pattern, 0))

    add(phrase, WEIGHT_PHRASE)
    for key, expansions in SYNONYMS.items():
        if re.search(rf"\b{re.escape(key)}\b", phrase):
            for expansion in expansions:
                add(expansion, WEIGHT_SYNONYM)
    for word in re.findall(r"[a-z0-9']+", phrase):
        if len(word) >= 3 and word not in STOPWORDS:
            add(word, WEIGHT_WORD)
    return patterns


# --------------------------------------------------------------------------- tools

def find_model(conn, model_number: str, brand: str | None = None) -> dict:
    rows = conn.execute(
        FIND_MODEL_SQL, {"model_key": _model_key(model_number), "brand": _clean(brand)}
    ).fetchall()
    if not rows:
        return {"status": "not_found", "model_number": model_number, "brand": brand, "matches": []}
    return {"status": "ambiguous" if len(rows) > 1 else "found", "matches": rows}


def list_diagrams(conn, model_number: str, brand: str | None = None) -> dict:
    model, early = _resolve_model(conn, model_number, brand)
    if early:
        return early
    diagrams = conn.execute(LIST_DIAGRAMS_SQL, {"model_id": model["model_id"]}).fetchall()
    return {"status": "found", "model": model, "diagrams": diagrams}


def parts_on_diagram(conn, diagram_id: str, callout_number: str | None = None) -> dict:
    diagram = conn.execute(DIAGRAM_SQL, {"diagram_id": diagram_id.strip()}).fetchone()
    if diagram is None:
        raise ToolInputError(
            f"Unknown diagram_id {diagram_id!r}. Use a diagram_id returned by list_diagrams."
        )
    callout = _clean(callout_number)
    callouts = conn.execute(
        PARTS_ON_DIAGRAM_SQL, {"diagram_id": diagram["diagram_id"], "callout": callout}
    ).fetchall()
    status = "found" if callouts else "callout_not_found"
    return {"status": status, "diagram": diagram, "callouts": callouts}


def part_details(conn, part_number: str) -> dict:
    rows = conn.execute(
        PART_CHAIN_SQL, {"part_number": part_number.strip(), "max_depth": CHAIN_MAX_DEPTH}
    ).fetchall()
    if not rows:
        return {"status": "not_found", "part_number": part_number}

    # Group listing rows under their part, keeping chain order.
    chain: list[dict] = []
    for row in rows:
        if not chain or chain[-1]["part_number"] != row["part_number"]:
            chain.append({
                "part_id": row["part_id"],
                "part_number": row["part_number"],
                "description": row["description"],
                "listings": [],
            })
        if row["listing_id"] is not None:
            chain[-1]["listings"].append({
                "listing_id": row["listing_id"],
                "retailer": row["retailer"],
                "price": row["price"],
                "availability_status": row["availability_status"],
                "listing_url": row["listing_url"],
                "scraped_at": row["scraped_at"],
            })

    asked, current = chain[0], chain[-1]
    replaces = conn.execute(PART_REPLACES_SQL, {"part_id": asked["part_id"]}).fetchall()
    return {
        "status": "found",
        "part_number": asked["part_number"],
        "description": asked["description"],
        "superseded": len(chain) > 1,
        "current_part_number": current["part_number"],
        "replaces": [r["part_number"] for r in replaces],
        "replacement_chain": chain,
    }


def search_parts(conn, model_number: str, repair_terms: str, brand: str | None = None) -> dict:
    if not repair_terms.strip():
        raise ToolInputError("repair_terms is empty.")
    model, early = _resolve_model(conn, model_number, brand)
    if early:
        return early
    patterns = _search_patterns(repair_terms)
    rows = conn.execute(SEARCH_PARTS_SQL, {
        "model_id": model["model_id"],
        "patterns": [_escape_like(p) for p in patterns],
        "weights": list(patterns.values()),
        "limit": SEARCH_LIMIT,
    }).fetchall()
    return {
        "status": "found" if rows else "no_match",
        "model": model,
        "search_terms": list(patterns),
        "parts": rows,
    }


# --------------------------------------------------------------------------- dispatch

HANDLERS = {
    "find_model": find_model,
    "list_diagrams": list_diagrams,
    "parts_on_diagram": parts_on_diagram,
    "part_details": part_details,
    "search_parts": search_parts,
}


def _json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Not JSON serializable: {type(value).__name__}")


def run_tool(conn, name: str, tool_input: dict, handlers: dict = HANDLERS) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON content for tool_result, is_error)."""
    handler = handlers.get(name)
    if handler is None:
        return json.dumps({"error": f"Unknown tool {name!r}."}), True
    try:
        result = handler(conn, **tool_input)
        return json.dumps(result, default=_json_default, separators=(",", ":")), False
    except ToolInputError as exc:
        return json.dumps({"error": str(exc)}), True
    except psycopg.Error as exc:
        return json.dumps({"error": f"Database error: {exc.__class__.__name__}"}), True
    finally:
        conn.rollback()  # read-only: end the transaction, never hold it open
