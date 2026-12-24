import sys
from pathlib import Path
from eval_utils import load_cases
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from auth import connect_neon


def execute_sql_gold(client, sql):
    return client.execute(sql).fetchall()


def result_to_gold(result: list):
    # Document cases select no part_number: keep the rows, so the judge sees the source text.
    if result and "part_number" not in result[0]:
        return {"document_rows": result}
    return {"part_numbers": [row.get("part_number") for row in result]}


if __name__ == "__main__":
    cases = load_cases(ROOT / "evals" / "cases.yaml")
    neon_client = connect_neon()

    for case in cases:
        gold_sql = case.get("gold_sql")
        if case.get("expected_behavior") != "answer":
            continue
        if gold_sql:
            result = execute_sql_gold(neon_client, gold_sql)
            case["gold"] = result_to_gold(result)
    
    with open(ROOT / "evals" / "cases_gold.yaml", "w") as f:
        yaml.safe_dump(cases, f)