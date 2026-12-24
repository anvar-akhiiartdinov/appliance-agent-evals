"""Claude tool definitions for the document tools in doc_tools.py.

Same strict-mode rules as postgres_tool_definitions.py.
"""

MODEL_NUMBER = {
    "type": "string",
    "description": "Model number as returned by find_model.",
}
BRAND = {
    "type": "string",
    "description": (
        "Brand as returned by find_model. Include when the model number is shared "
        "by more than one brand."
    ),
}

SEARCH_MANUAL = {
    "name": "search_manual",
    "description": (
        "Search the troubleshooting and care sections of one model's owner's manual. "
        "Use for symptoms ('won't drain', 'clothes too wet'), cleaning and maintenance. "
        "For a code on the display, use lookup_error_code instead. Returns up to 5 "
        "chunks with chunk_id, document, section, page, source_url and text; name the "
        "document and page when you use one. The chunks are the closest matches, not "
        "guaranteed answers: if none covers the question, say the manual doesn't. "
        "Manuals name components in words only, so get part numbers, prices and stock "
        "from search_parts and part_details. Status 'no_manual' means we have no manual "
        "for this model; 'no_match' means nothing in it is related."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "model_number": MODEL_NUMBER,
            "brand": BRAND,
            "question": {
                "type": "string",
                "description": "The symptom or question in the user's words, e.g. 'washer leaves clothes soaking wet'.",
            },
        },
        "required": ["model_number", "question"],
        "additionalProperties": False,
    },
}

LOOKUP_ERROR_CODE = {
    "name": "lookup_error_code",
    "description": (
        "Look up what a code on the appliance's display means for one model. Always use "
        "this before explaining a code: the same code means different things on "
        "different brands. Matches the code exactly, ignoring case, spaces and leading "
        "zeros. Returns meaning, checks, components (likely failed parts in words, when "
        "the source names one), page, document and source_url. If several sources match and "
        "disagree, go by the model's own manual and say that the other source differs. To find the part to "
        "order, pass the component to search_parts. Status 'code_not_found' lists the "
        "known_codes for the model: ask the user to re-read the display, and don't guess "
        "a meaning. 'no_codes_listed' means the manual has no code table; 'no_manual' "
        "means we have no manual for this model."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "model_number": MODEL_NUMBER,
            "brand": BRAND,
            "code": {
                "type": "string",
                "description": "The code as the user read it from the display, e.g. 'F5 E2' or 'nd'.",
            },
        },
        "required": ["model_number", "code"],
        "additionalProperties": False,
    },
}

SEARCH_REPAIR_GUIDES = {
    "name": "search_repair_guides",
    "description": (
        "Search step-by-step guides for replacing a part, such as a drain pump or door "
        "latch. Use when the user asks how to do a repair, not what is wrong. Guides are "
        "written for a type of appliance, not a model, so tell the user that details can "
        "differ on theirs. Never use for gas, sealed-refrigerant or high-voltage repairs: "
        "refer those to a technician. Returns the closest guide whole, with document, "
        "source_url and its sections in order, plus the titles in other_guides. Check that "
        "the guide is for the part the user asked about: the closest match can be a "
        "different repair, and then we have no guide for theirs. Status 'no_guides' or 'no_match' means we have no "
        "guide for this: say so, and don't write steps from memory."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "appliance_type": {"type": "string", "enum": ["washer", "dryer", "dishwasher"]},
            "task": {
                "type": "string",
                "description": "The repair in a few words, e.g. 'replace the drain pump on a front-load washer'.",
            },
        },
        "required": ["appliance_type", "task"],
        "additionalProperties": False,
    },
}

DOC_TOOLS = [SEARCH_MANUAL, LOOKUP_ERROR_CODE, SEARCH_REPAIR_GUIDES]
