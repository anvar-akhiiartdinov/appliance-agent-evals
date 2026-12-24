"""Summarize eval reports as Markdown tables for the README.

    python evals/summarize.py                   # evals/reports/*.yaml
    python evals/summarize.py path/to/reports   # another folder of reports
"""
import json
import math
import sys
from pathlib import Path
from statistics import mean, median

import yaml

ROOT = Path(__file__).resolve().parent.parent
TIERS = {"single": "Single lookup", "multi": "Multi-hop", "should_not_answer": "Should not answer"}
PRICES = {"claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50)}  # USD per million tokens: input, output


def score_case(row: dict, expected: dict[str, str]) -> dict:
    """Flatten one report row, and decide whether the case passes every check."""
    judge, graders = json.loads(row["judge_data"]["answer"]), row["graders_scores"]
    price_in, price_out = PRICES[row["model"]]
    case = {
        "id": row["id"],
        "tier": row["tier"],
        "correctness": judge["correctness"],
        "behavior": judge["behavior"] == expected[row["id"]],
        "recall": graders["tool_scores"]["tool_recall"],
        "precision": graders["tool_scores"]["tool_precision"],
        "args": mean(graders["tool_args"].values()),
        "grounded": all(graders["parts_callout_grounded"].values()),
        "gold": graders["gold_recall"]["gold_recall"],  # None when the case has no gold part numbers
        "latency": row["latency_s"] + sum(t["latency"] for t in row["tool_calls"]),
        "cost": (row["usage"]["input_tokens"] * price_in + row["usage"]["output_tokens"] * price_out) / 1e6,
    }
    # Tool precision is left out: an extra lookup costs time but doesn't make the answer wrong.
    case["passed"] = (case["correctness"] == 2 and case["behavior"] and case["recall"] == 1 and case["args"] == 1
                      and case["grounded"] and case["gold"] in (None, 1))
    return case


def p90(values: list[float]) -> float:
    return sorted(values)[math.ceil(0.9 * len(values)) - 1]


def _count(cases, key) -> str:
    return f"{sum(c[key] for c in cases)}/{len(cases)}"


METRICS = [
    ("**Passed every check**", lambda cs: _count(cs, "passed")),
    ("Judge: mean correctness (0–2)", lambda cs: f"{mean(c['correctness'] for c in cs):.2f}"),
    ("Judge: full score", lambda cs: f"{sum(c['correctness'] == 2 for c in cs)}/{len(cs)}"),
    ("Judge: expected behavior", lambda cs: _count(cs, "behavior")),
    ("Code: gold part numbers found", lambda cs: f"{mean(c['gold'] for c in cs if c['gold'] is not None):.2f}"),
    ("Code: answer grounded in tool results", lambda cs: _count(cs, "grounded")),
    ("Code: tool recall", lambda cs: f"{mean(c['recall'] for c in cs):.2f}"),
    ("Code: tool precision", lambda cs: f"{mean(c['precision'] for c in cs):.2f}"),
    ("Code: required arguments correct", lambda cs: f"{mean(c['args'] for c in cs):.2f}"),
    ("Latency: median", lambda cs: f"{median(c['latency'] for c in cs):.1f} s"),
    ("Latency: 90th percentile", lambda cs: f"{p90([c['latency'] for c in cs]):.1f} s"),
    ("Agent cost per 100 questions", lambda cs: f"${100 * mean(c['cost'] for c in cs):.2f}"),
]


def _table(header: list[str], rows: list[list[str]]) -> str:
    return "\n".join("| " + " | ".join(r) + " |" for r in [header, ["---"] * len(header), *rows])


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evals" / "reports"
    expected = {c["id"]: c["expected_behavior"]
                for c in yaml.safe_load((ROOT / "evals" / "cases_gold.yaml").read_text())}
    runs = {}
    for path in sorted(folder.glob("*.yaml"), key=lambda p: -PRICES[p.stem][0]):
        runs[path.stem] = [score_case(row, expected) for row in yaml.safe_load(path.read_text())]

    names = [f"`{model}`" for model in runs]
    print(_table(["Metric", *names], [[label, *(f(cases) for cases in runs.values())] for label, f in METRICS]))
    print("\nPassed every check, and mean correctness, by tier:\n")
    print(_table(["Tier", "Cases", *names], [
        [label, str(sum(c["tier"] == tier for c in next(iter(runs.values())))),
         *(f"{_count(cs, 'passed')}, {mean(c['correctness'] for c in cs):.2f}"
           for cs in ([c for c in cases if c["tier"] == tier] for cases in runs.values()))]
        for tier, label in TIERS.items()]))
    print("\nCases that missed a check:\n")
    for model, cases in runs.items():
        for c in cases:
            if not c["passed"]:
                print(f"- {model} {c['id']}: " + ", ".join(
                    f"{k}={c[k]}" for k in ("correctness", "behavior", "recall", "args", "grounded", "gold")))


if __name__ == "__main__":
    main()
