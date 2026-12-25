"""The agent loop with a scripted model and no database."""
import json
from types import SimpleNamespace

import agent_functions

USAGE = SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
TOOL_CALL = SimpleNamespace(type="tool_use", id="t1", name="find_model", input={"model_number": "XY100"})


def _run(monkeypatch, run_tool):
    """One tool call, then a final answer. Returns the run and the tool_result block sent to the model."""
    replies = [
        SimpleNamespace(content=[TOOL_CALL], stop_reason="tool_use", usage=USAGE),
        SimpleNamespace(content=[SimpleNamespace(type="text", text="done")], stop_reason="end_turn", usage=USAGE),
    ]
    requests = []

    def create(**kwargs):
        requests.append(list(kwargs["messages"]))
        return replies[len(requests) - 1]

    monkeypatch.setattr(agent_functions, "run_tool", run_tool)
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    run = agent_functions.run_tool_loop(client, None, "q", tools=[], model="stub")
    return run, requests[1][-1]["content"][0]


def test_tool_result_is_encoded_once(monkeypatch):
    run, block = _run(monkeypatch, lambda conn, name, args: ('{"status":"found"}', False))
    assert block == {"type": "tool_result", "tool_use_id": "t1", "content": '{"status":"found"}', "is_error": False}
    assert run.answer == "done" and run.turns == 2 and run.tool_calls[0]["name"] == "find_model"


def test_tool_crash_is_reported_to_the_model(monkeypatch):
    def crash(conn, name, args):
        raise RuntimeError("boom")

    _, block = _run(monkeypatch, crash)
    assert json.loads(block["content"]) == {"error": "boom"} and block["is_error"]
