"""Run every eval case on one or more models and write one report per model.

    python evals/run_evals.py                              # EVAL_MODELS from agent_configs.py
    python evals/run_evals.py --models claude-haiku-5-5
"""
import argparse
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_configs import EVAL_MODELS, SYSTEM_PROMPT_WITH_DOCS
from agent_functions import run_tool_loop
from auth import connect_neon, get_ant_client
from embeddings import embed_query
from eval_utils import load_cases
from graders import gold_recall, parts_callout_grounded, tool_args, tool_scores
from judge import judge_call
from tools import ALL_TOOLS

REPORTS = ROOT / "evals" / "reports"
_thread = threading.local()


def _connection():
    """One database connection per worker thread, because a connection can't be shared."""
    if not hasattr(_thread, "conn"):
        _thread.conn = connect_neon()
    return _thread.conn


def run_case(client_ant, model: str, case: dict) -> dict:
    result = run_tool_loop(
        client_ant=client_ant,
        client_pg=_connection(),
        user_msg=case["question"],
        tools=ALL_TOOLS,
        system=SYSTEM_PROMPT_WITH_DOCS,
        model=model,
    )
    answer = result.answer or ""  # None when the agent ran out of turns
    graders_scores = {
        "tool_scores": tool_scores([tool["name"] for tool in result.tool_calls], case["expected_tools"]),
        "tool_args": tool_args(result.tool_calls, case["required_args"]),
        "parts_callout_grounded": parts_callout_grounded(answer, result.tool_calls),
        "gold_recall": gold_recall(answer, case.get("gold", {}).get("part_numbers")),
    }
    judge_resp = judge_call(client=client_ant, case=case, answer=answer, tool_calls=result.tool_calls)
    print(f"{model}  {case['id']}", flush=True)
    return {
        "id": case["id"],
        "question": case["question"],
        "tier": case["tier"],
        "expected_behavior": case["expected_behavior"],
        "graders_scores": graders_scores,
        "judge_data": judge_resp.model_dump(mode="json"),
        **result.model_dump(mode="json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", default=EVAL_MODELS)
    parser.add_argument("--workers", type=int, default=4,
                        help="cases run at once; keep it low, because rate-limit retries inflate latency")
    args = parser.parse_args()

    client_ant = get_ant_client()
    cases = load_cases(ROOT / "evals" / "cases_gold.yaml")
    embed_query("warm up")  # load the embedding model once, before the threads need it
    with ThreadPoolExecutor(args.workers) as pool:
        # Case by case across models, so every model runs under the same conditions.
        futures = {(model, case["id"]): pool.submit(run_case, client_ant, model, case)
                   for case in cases for model in args.models}
        REPORTS.mkdir(exist_ok=True)
        for model in args.models:
            report = [futures[model, case["id"]].result() for case in cases]
            with open(REPORTS / f"{model}.yaml", "w") as f:
                yaml.safe_dump(report, f)


if __name__ == "__main__":
    main()
