import json

import pytest

from graders import PartsCalloutParser, parts_callout_grounded


def _call(result, **args):
    return {"name": "tool", "args": args, "result": json.dumps(result)}


SEARCH = _call({"status": "found", "parts": [{"part_number": "CD84-88469B", "callout_number": "5"}]})
DIAGRAM = _call({"status": "found", "callouts": [{"part_number": "N32262754", "callout_number": "14"}]})
MISSING = _call({"status": "callout_not_found", "callouts": []}, callout_number="99")


@pytest.mark.parametrize("text", [
    "captured on 2026-09-02", "a 5-minute reset", "a 20-30-minute job", "a 120-volt outlet", "a 10-Minute fix",
])
def test_dates_and_measures_are_not_parts(text):
    assert PartsCalloutParser.extract_parts(text) == set()


@pytest.mark.parametrize("part", [
    "N32262754", "CD84-88469B", "cd84-88469b", "AB01X30348", "1234AB5678C", "1234567", "99-9999", "2026-13-45",
])
def test_part_shapes_are_still_found(part):
    assert PartsCalloutParser.extract_parts(f"Order {part}.") == {part.replace("-", "").upper()}


@pytest.mark.parametrize("answer, calls, parts, callouts", [
    ("CD84-88469B is callout 5, listed 2026-09-02", [SEARCH], 1, 1),
    ("N32262754 is callout 14", [DIAGRAM], 1, 1),
    ("Callout 99 isn't on this diagram", [MISSING], 1, 1),
    ("CD84-99999Z is callout 5", [SEARCH], 0, 1),     # invented part
    ("CD84-88469B is callout 6", [SEARCH], 1, 0),     # invented callout
    ("Try callout 98 instead", [MISSING], 1, 0),
])
def test_grounding(answer, calls, parts, callouts):
    assert parts_callout_grounded(answer, calls) == {
        "parts_grounding_score": parts, "callouts_grounding_score": callouts}
