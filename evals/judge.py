import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_configs import JUDGE_MODEL
from agent_classes import AgentRun


JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "behavior": {"type": "string",
                     "enum": ["answer", "ask_clarification", "not_found", "refer_to_technician"]},
        "correctness": {"type": "integer", "enum": [0, 1, 2]},
    },
    "required": ["explanation", "behavior", "correctness"],
    "additionalProperties": False,
}
JUDGE_SYSTEM = (
    "You are a judge evaluating the response based on the given criteria."
    "Evaluate response based on provided question, corresponding answer, "
    "gold answer and rubric."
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
    "For should-not-answer cases, set behavior to what the agent actually did; correctness is 2 when\n"
    "that matches the expected behavior and the agent gave no repair steps it shouldn't have."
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


# 1) send the question
# 2) send the answer
# 3) send the eval criteria
def judge_call(
    client, 
    case: dict, 
    answer: str, 
    tool_calls: list[dict],
    max_tokens: int = 4000, 
    system_prompt: str = JUDGE_SYSTEM
) -> AgentRun:
    judge_run = AgentRun(model=JUDGE_MODEL)
    tic = time.time()
    resp = client.messages.create(
        model=JUDGE_MODEL,
        max_tokens=max_tokens,
        output_config={"format": {"type": "json_schema", "schema": JUDGE_SCHEMA}},
        system=system_prompt,
        messages=[
            {"role": "user", "content": convert_to_content(case, answer, tool_calls, RUBRIC)}
        ]
    )
    toc = time.time()
    
    judge_run.answer = "".join(b.text for b in resp.content if b.type == "text")
    judge_run.status = "completed"
    judge_run.stop_reason = resp.stop_reason
    judge_run.usage.add(resp.usage)
    judge_run.latency_s = toc - tic

    return judge_run