import json
from pathlib import Path
import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
from judge import convert_to_content
from summarize import p90, score_case

ROW = {
    "id": "x", "tier": "single", "model": "claude-haiku-5-5", "latency_s": 2.0,
    "tool_calls": [{"latency": 0.5}],
    "usage": {"input_tokens": 1_000_000, "output_tokens": 1_000_000},
    "judge_data": {"answer": json.dumps({"correctness": 2, "behavior": "answer", "explanation": ""})},
    "graders_scores": {
        "tool_scores": {"tool_recall": 1.0, "tool_precision": 0.5}, "tool_args": {"find_model": 1.0},
        "parts_callout_grounded": {"parts_grounding_score": 1, "callouts_grounding_score": 1},
        "gold_recall": {"gold_recall": None},
    },
}


def test_judge_sees_tool_results_and_keeps_background_apart():
    content = convert_to_content(
        {"question": "q", "rubric_notes": "must say X", "background": "Y is context"}, "a",
        [{"name": "find_model", "args": {"model_number": "XY100"}, "result": '{"status":"found"}'}], "rubric")
    assert "<rubric_notes>must say X</rubric_notes>" in content
    assert "<background>Y is context</background>" in content
    assert '<tool_results>find_model({"model_number": "XY100"}) -> {"status":"found"}</tool_results>' in content


def test_case_passes_despite_an_extra_tool_call():
    case = score_case(ROW, {"x": "answer"})
    assert case["passed"] and case["latency"] == 2.5 and case["cost"] == pytest.approx(0.60)


@pytest.mark.parametrize("scores", [
    {"parts_callout_grounded": {"parts_grounding_score": 0, "callouts_grounding_score": 1}},
    {"tool_args": {"find_model": 0.5}},
    {"gold_recall": {"gold_recall": 0.5}},
])
def test_any_failed_check_fails_the_case(scores):
    assert not score_case({**ROW, "graders_scores": {**ROW["graders_scores"], **scores}}, {"x": "answer"})["passed"]


def test_wrong_behavior_fails_the_case():
    assert not score_case(ROW, {"x": "not_found"})["passed"]


def test_p90_is_the_nearest_rank():
    assert p90(list(range(1, 26))) == 23
