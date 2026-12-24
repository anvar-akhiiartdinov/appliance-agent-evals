import os
import time
from tools import run_tool
import json
from agent_classes import AgentRun


MODEL_DEFAULT = os.environ.get("LLM_MODEL", "claude-sonnet-5-5")


def run_tool_loop(
    client_ant,
    client_pg,
    user_msg: str,
    tools: list[dict],
    system: str = "",
    model: str = MODEL_DEFAULT,
    max_turns: int = 8,
    max_tokens: int = 2048,
    history: list | None = None
):  
    agent_run = AgentRun(
        model=model, 
        traces=[{"type": "input", "content": user_msg}],
    )
    messages = list(history or []) + [{"role": "user", "content": user_msg}]
    tic = time.time()
    for turn in range(max_turns):
        resp = client_ant.messages.create(
            model=model,
            messages=messages,
            system=system,
            max_tokens=max_tokens,
            tools=tools,
        )
        toc = time.time()
        agent_run.usage.add(resp.usage)
        agent_run.latency_s += toc - tic
        agent_run.turns = turn + 1
        agent_run.traces.append(
            {"turn": turn, "type": "output", "content": resp.content, "latency": toc - tic}
        )
        messages.append({"role": "assistant", "content": resp.content})
        agent_run.stop_reason = resp.stop_reason
        agent_run.status = "finished" if resp.stop_reason != "tool_use" else "running"
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text")
            agent_run.answer = text
            return agent_run
        
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            tool_name, tool_args = block.name, block.input
            try:
                tic = time.time()
                result, is_err = run_tool(client_pg, tool_name, tool_args)
                toc = time.time()
                agent_run.tool_calls.append(
                    {
                        "name": tool_name,
                        "args": tool_args,
                        "result": result,
                        "is_error": is_err,
                        "latency": toc - tic
                    }
                )
            except Exception as e:
                result, is_err = {"error": str(e)}, True
                tic, toc = 0, 0

            agent_run.traces.append(
                {
                    "turn": turn, 
                    "type": "tool_use", 
                    "tool_name": tool_name,
                    "tool_result": result,
                    "content": block.input, 
                    "is_error": is_err,
                    "latency": toc - tic
                }
            )
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result, default=str),
                    "is_error": is_err
                }
            )
        messages.append({"role": "user", "content": results})
        tic = time.time()

    return agent_run
