from ast import literal_eval
import json
import re

# Part numbers come in many shapes: N32262754, CD84-88469B, AB01X30348, 1234AB5678C, 99-9999 ...
# Rule: a single token of letters/digits/hyphens, at least one digit, at least 5 letters or digits.
PART_RE = re.compile(r"""
    (?<![A-Za-z0-9-])            # start of a token
    (?=[A-Za-z0-9-]*\d)          # contains at least one digit
    (?=(?:[A-Za-z0-9]-?){5})     # at least 5 letters/digits (hyphens don't count)
    [A-Za-z0-9]+(?:-[A-Za-z0-9]+)*
    (?![A-Za-z0-9-])             # end of a token
""", re.X)

# Callout shapes in hotspots: 14, 15A, A123, 1-2, 1-2-3, AA12 ...
CALLOUT_ONE = r"[A-Z]{0,2}\d{1,4}[A-Z]?(?:-\d{1,3})*"
CALLOUT_ONE_RE = re.compile(CALLOUT_ONE, re.I)

# Requires a keyword before the number, because a bare "14" in prose is ambiguous.
# Handles lists: "callouts 12, 14 and 15A", "item #A123"
CALLOUT_RE = re.compile(rf"""
    \b(?:callouts?|items?|ref(?:erence)?s?|keys?|position)\s*(?:\#|no\.?|number)?\s*
    ((?:{CALLOUT_ONE})(?:\s*(?:,|and|&|or|/)\s*\#?(?:{CALLOUT_ONE}))*)
    \b""", re.X | re.I)

NOT_PARTS = {"R134A", "R600A", "R410A"}   # refrigerant names that match the part shape

# Prose that matches the part shape: dates (2026-09-02) and measures (5-minute, 20-30-minute).
NOT_PART_RE = re.compile(r"""
    (?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])
    | \d+(?:-\d+)*(?:-[A-Za-z][a-z]+)+
""", re.X)


class PartsCalloutParser():
    def __init__(self, answer: str):
        self.answer = answer
        self.parts = self.extract_parts(answer)
        self.callouts = self.extract_callouts(answer)
    
    @staticmethod
    def extract_parts(answer: str) -> set[str]:
        found = {m.replace("-", "").upper() for m in PART_RE.findall(answer)
                 if not NOT_PART_RE.fullmatch(m)}
        return found - NOT_PARTS

    @staticmethod
    def extract_callouts(answer: str) -> set[str]:
        return {c.upper() for m in CALLOUT_RE.findall(answer) for c in CALLOUT_ONE_RE.findall(m)}


def tool_scores(called: list[str], expected: list[str]) -> dict:
    recall = sum([1 if c in called else 0 for c in expected]) / len(expected) if expected else 0
    precision = sum([1 if c in expected else 0 for c in called]) / len(called) if called else 0
    return {"tool_precision": precision, "tool_recall": recall}


def tool_args(tools_calls: list[dict], required_args: dict) -> dict:
    scores = {}
    for tool_name, args in required_args.items():
        tool_call = next((call for call in tools_calls if call["name"] == tool_name), None)
        if not tool_call:
            scores[tool_name] = 0
            continue
        matched_args = [1 for k, v in args.items() if tool_call["args"].get(k) == v]
        scores[tool_name] = sum(matched_args) / len(args) if args else 0
    return scores


def parts_callout_grounded(answer: str, tools_calls: list[dict]) -> dict:
    pc = PartsCalloutParser(answer)
    parts, callouts = pc.parts, pc.callouts

    tool_parts, tool_callouts = set(), set()
    for tool_data in tools_calls:
        tool_parts.update(PartsCalloutParser.extract_parts(tool_data["result"]))
        data = json.loads(tool_data["result"])
        # parts_on_diagram returns "callouts"; search_parts returns "parts".
        for row in data.get("callouts", []) + data.get("parts", []):
            tool_callouts.add(str(row["callout_number"]).upper())
        # Saying that a callout isn't on the diagram is grounded too.
        if data.get("status") == "callout_not_found":
            tool_callouts.add(str(tool_data["args"]["callout_number"]).strip().upper())

    return {
        "parts_grounding_score": 0 if parts - tool_parts else 1,
        "callouts_grounding_score": 0 if callouts - tool_callouts else 1
    }


def gold_recall(answer: str, gold_parts: list[str] | None) -> dict:
    parts_in_answer = PartsCalloutParser.extract_parts(answer)
    if not gold_parts:
        return {"gold_recall": None}
    gold_parts = [p.replace("-", "").upper() for p in gold_parts]
    return {
        "gold_recall": (
            sum([1 if p in parts_in_answer else 0 for p in gold_parts]) / len(gold_parts) 
            if gold_parts
            else 0
        )
    }
    