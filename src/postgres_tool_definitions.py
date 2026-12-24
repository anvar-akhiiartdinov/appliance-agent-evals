"""Claude tool definitions for the Postgres (Neon) parts database.

Definitions only: pass POSTGRES_TOOLS as `tools=` to client.messages.create().
The implementations are in postgres_tools.py.

Strict mode notes:
- `strict: True` guarantees tool_use.input matches the schema.
- Every object needs `additionalProperties: False`.
- Strict mode does not support minLength/maxLength/minimum/maximum,
  so validate lengths and ranges in the tool implementation.
- Optional fields are simply left out of `required`.
"""

FIND_MODEL = {
    "name": "find_model",
    "description": (
        "Look up an appliance model in the parts catalog by its model number. "
        "Use this first whenever the user mentions a model number, before any other "
        "parts tool. A rebadged model number can belong to several brands, so the "
        "result may contain more than one match; if it does and the user has not "
        "named a brand, ask the user which brand they have instead of guessing. "
        "An empty result means the model is not in the catalog: say so, and do not "
        "invent parts for it. Returns status ('found', 'ambiguous' or 'not_found') "
        "and matches with model_id, brand, model_number and model_url."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "model_number": {
                "type": "string",
                "description": (
                    "Model number exactly as the user gave it, e.g. 'NVW4510SW0'. "
                    "Case and dashes are normalized by the tool."
                ),
            },
            "brand": {
                "type": "string",
                "description": (
                    "Brand name, e.g. 'Norvik'. Include only if the user stated it "
                    "or an earlier find_model result made it unambiguous."
                ),
            },
        },
        "required": ["model_number"],
        "additionalProperties": False,
    },
}

LIST_DIAGRAMS = {
    "name": "list_diagrams",
    "description": (
        "List the exploded parts diagrams for one model, such as 'Installation parts' "
        "or 'Door parts'. Call after find_model has resolved the model to a single "
        "brand. Use the diagram titles to pick the diagram that matches the area of "
        "the appliance the user is asking about, then call parts_on_diagram. "
        "Returns diagram_id, diagram_set_id and title for each diagram. If status is "
        "'ambiguous', ask the user which brand; if 'not_found', the model is not in "
        "the catalog."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "model_number": {
                "type": "string",
                "description": "Model number as returned by find_model.",
            },
            "brand": {
                "type": "string",
                "description": (
                    "Brand as returned by find_model. Required in practice when the "
                    "model number is shared by more than one brand."
                ),
            },
        },
        "required": ["model_number"],
        "additionalProperties": False,
    },
}

PARTS_ON_DIAGRAM = {
    "name": "parts_on_diagram",
    "description": (
        "Get the callouts on one parts diagram, with the part number and description "
        "at each callout. Pass callout_number to get a single callout when the user "
        "refers to a specific number on the diagram. Use a diagram_id from "
        "list_diagrams; never construct one. Returns the diagram (title, model, "
        "brand) and hotspot_id, callout_number, part_number and description for "
        "each callout. Status 'callout_not_found' means that callout number is not "
        "on this diagram."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "diagram_id": {
                "type": "string",
                "description": "Diagram ID exactly as returned by list_diagrams.",
            },
            "callout_number": {
                "type": "string",
                "description": (
                    "Callout label as printed on the diagram, e.g. '12' or '12A'. "
                    "Omit to return every callout on the diagram."
                ),
            },
        },
        "required": ["diagram_id"],
        "additionalProperties": False,
    },
}

PART_DETAILS = {
    "name": "part_details",
    "description": (
        "Get full details for one part number: description, replacement chain "
        "(which part it was superseded by, and which parts it replaced), and retailer "
        "listings with price and availability code. Use this whenever the user asks "
        "whether a part is in stock, what it costs, or what replaced it. If the part "
        "has been superseded (superseded: true), report current_part_number and its "
        "listing rather than the original. replacement_chain runs from the asked-for "
        "part to the current part, each with listings (listing_id, retailer, price, "
        "availability_status such as 'in_stock', 'backorder' or 'discontinued', scraped_at). A part with no "
        "listings has no known price or stock status: say so instead of estimating."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "part_number": {
                "type": "string",
                "description": (
                    "Part number exactly as returned by another tool, e.g. from "
                    "parts_on_diagram or search_parts."
                ),
            },
        },
        "required": ["part_number"],
        "additionalProperties": False,
    },
}

SEARCH_PARTS = {
    "name": "search_parts",
    "description": (
        "Search the parts catalog for one model using everyday repair words, such as "
        "'door won't latch', 'water inlet valve' or 'ice maker not filling'. The tool "
        "maps repair vocabulary to catalog terms with a synonym table, so pass the "
        "user's own words. Use when the user describes a symptom or a part by name "
        "rather than by diagram or callout. Returns up to 10 candidate parts ranked "
        "by score, each with part_number, description, diagram_id, diagram_title, "
        "callout_number and the matched_terms that hit. Status 'no_match' means "
        "nothing matched: try other words or browse with list_diagrams."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "model_number": {
                "type": "string",
                "description": "Model number as returned by find_model.",
            },
            "brand": {
                "type": "string",
                "description": (
                    "Brand as returned by find_model. Include when the model number "
                    "is shared by more than one brand."
                ),
            },
            "repair_terms": {
                "type": "string",
                "description": (
                    "The symptom or part name in the user's words, e.g. "
                    "'drain pump noisy'."
                ),
            },
        },
        "required": ["model_number", "repair_terms"],
        "additionalProperties": False,
    },
}

POSTGRES_TOOLS = [
    FIND_MODEL,
    LIST_DIAGRAMS,
    PARTS_ON_DIAGRAM,
    PART_DETAILS,
    SEARCH_PARTS,
]
