"""All agent tools in one place: the parts catalog and the documents."""

import postgres_tools
from doc_tool_definitions import DOC_TOOLS
from doc_tools import DOC_HANDLERS
from postgres_tool_definitions import POSTGRES_TOOLS

ALL_TOOLS = POSTGRES_TOOLS + DOC_TOOLS
HANDLERS = {**postgres_tools.HANDLERS, **DOC_HANDLERS}


def run_tool(conn, name: str, tool_input: dict) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON content for tool_result, is_error)."""
    return postgres_tools.run_tool(conn, name, tool_input, HANDLERS)
