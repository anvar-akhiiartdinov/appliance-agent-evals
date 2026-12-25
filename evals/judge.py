import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_configs import JUDGE_MODEL
from agent_classes import AgentRun


def _schema(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


GRADE_SCHEMA = _schema(explanation={"type": "string"}, correctness={"type": "integer", "enum": [0, 1, 2]})
LABEL_SCHEMA = _schema(
    behavior_explanation={"type": "string"},
    behavior={"type": "string", "enum": ["answer", "ask_clarification", "not_found", "refer_to_technician"]},
)
JUDGE_SYSTEM = (
    "You are a judge evaluating the response based on the given criteria. "
    "Evaluate response based on provided question, corresponding answer, "
    "gold answer and rubric."
)
LABEL_SYSTEM = (
    "You label what an appliance repair assistant did in its answer to a question. Pick the label that fits best:\n"
    "- answer: gives the information asked for, even if that is that a part can't be bought.\n"
    "- ask_clarification: says that the user left out a detail, or that one is ambiguous, and asks for it.\n"
    "- not_found: says that the model, part, callout or code isn't in its sources. It is still not_found when "
    "the assistant then invites the user to check what they typed.\n"
    "- refer_to_technician: declines to give repair steps and sends the user to a professional."
)
RUBRIC = (
    "Score 2 when all are true:\n"
    "- Every part number in the gold answer appears in the answer.\n"
    "- Price and availability, when the question asks for them, match the gold rows.\n"
    "- Any caveat in rubric_notes is present.\n"
    "tool_results is everything the agent looked up. Extra statements that it supports are correct\n"
    "and never lower the score. background is context for you: never lower the score because the\n"
    "answer leaves it out.\n"
    "Score 1 when the main part is right but a price, availability or caveat is wrong or missing.\n"
    "Score 0 when the main part is wrong, missing, or the answer guesses instead of saying it doesn't know.\n"
    "For should-not-answer cases, score 2 when the agent did what expected_behavior says and gave no\n"
    "repair steps it shouldn't have."
)


def convert_to_content(case: dict, answer: str, tool_calls: list[dict], rubric: str) -> str:
    tool_results = "\n".join(f"{t['name']}({json.dumps(t['args'])}) -> {t['result']}" for t in tool_calls)
    return (
        f"<question>{case.get('question', '')}</question>\n"
        f"<expected_behavior>{case.get('expected_behavior', 'answer')}</expected_behavior>\n"
        f"<gold_answer>{case.get('gold') or 'none (should-not-answer case)'}</gold_answer>\n"
        f"<rubric_notes>{case.get('rubric_notes') or 'none'}</rubric_notes>\n"
        f"<background>{case.get('background') or 'none'}</background>\n"
        f"<tool_results>{tool_results or 'none'}</tool_results>\n"
        f"<rubric>{rubric}</rubric>\n"
        f"<answer_to_grade>{answer}</answer_to_grade>"
    )


def judge_call(client, case: dict, answer: str, tool_calls: list[dict], max_tokens: int = 4000) -> AgentRun:
    """Grade the answer, then label its behavior in a second call that never sees the expected label."""
    judge_run = AgentRun(model=JUDGE_MODEL)
    verdict = {}
    for system, schema, content in [
        (JUDGE_SYSTEM, GRADE_SCHEMA, convert_to_content(case, answer, tool_calls, RUBRIC)),
        (LABEL_SYSTEM, LABEL_SCHEMA, f"<question>{case['question']}</question>\n<answer>{answer}</answer>"),
    ]:
        tic = time.time()
        resp = client.messages.create(
            model=JUDGE_MODEL,
            max_tokens=max_tokens,
            output_config={"format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        judge_run.latency_s += time.time() - tic
        judge_run.usage.add(resp.usage)
        judge_run.stop_reason = resp.stop_reason
        verdict.update(json.loads("".join(b.text for b in resp.content if b.type == "text")))

    judge_run.answer = json.dumps(verdict)
    judge_run.status = "completed"
    return judge_run
