import yaml


def load_cases(eval_path):
    with open(eval_path, "r") as f:
        cases = yaml.safe_load(f)
    return cases
