import sys
from pathlib import Path
from eval_utils import load_cases

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tools import ALL_TOOLS
from agent_configs import SYSTEM_PROMPT_WITH_DOCS, LLM_MODEL
from agent_functions import run_tool_loop
from auth import connect_neon, get_ant_client

from graders import tool_scores, tool_args, parts_callout_grounded, gold_recall
from judge import judge_call

if __name__ == "__main__":
    client_pg = connect_neon()
    client_ant = get_ant_client()
    cases = load_cases(ROOT / "evals" / "cases_gold.yaml")
    eval_reports = []
    for case in cases:
        print(f"Running case: {case['id']} : {case['question']}")
        result = run_tool_loop(
            client_ant=client_ant,
            client_pg=client_pg,
            user_msg=case["question"],
            tools=ALL_TOOLS,
            system=SYSTEM_PROMPT_WITH_DOCS,
            model=LLM_MODEL
        )
        graders_scores = {
            "tool_scores": tool_scores([tool["name"] for tool in result.tool_calls], case["expected_tools"]),
            "tool_args": tool_args(result.tool_calls, case["required_args"]),
            "parts_callout_grounded": parts_callout_grounded(result.answer, result.tool_calls),
            "gold_recall": gold_recall(result.answer, case.get("gold", {}).get("part_numbers"))
        }
        judge_resp = judge_call(
            client=client_ant,
            case=case,
            answer=result.answer
        )
        eval_reports.append({
            "id": case["id"],
            "question": case["question"],
            "tier": case.get("tier"),
            "graders_scores": graders_scores,
            "judge_data": judge_resp.model_dump(mode="json"),
            **result.model_dump(mode="json")
        })

    with open(ROOT / "evals" / "eval_reports.yaml", "w") as f:
        yaml.safe_dump(eval_reports, f)