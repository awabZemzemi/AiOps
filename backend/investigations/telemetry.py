"""Execution metadata derived from structured graph messages."""

from math import isfinite

from langchain_core.messages import AIMessage, ToolMessage

from agent.tools import get_tools

REGISTERED_TOOLS = {tool.name for tool in get_tools()}

def tool_metadata(messages) -> dict:
    """Count requested calls once, including calls whose execution failed.

    Results are matched by call ID so parallel/repeated calls are counted without
    double counting their ToolMessages. Text and tool arguments are never parsed.
    """
    names, call_ids = [], set()
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                names.append(call["name"])
                call_ids.add(call.get("id"))
    for message in messages:
        if isinstance(message, ToolMessage) and message.tool_call_id not in call_ids:
            names.append(message.name)
            call_ids.add(message.tool_call_id)
    replies = [m for m in messages if isinstance(m, AIMessage)]
    turns = [m.usage_metadata for m in replies]
    keys = ("input_tokens", "output_tokens")
    totals = {}
    if turns and all(u and all(type(u.get(k)) is int and u[k] >= 0 for k in keys) for u in turns):
        totals = {k: sum(u[k] for u in turns) for k in keys}
    durations = [m.response_metadata.get("model_duration_ms") for m in replies]
    if durations and all(type(d) in (int, float) and isfinite(d) and d >= 0 for d in durations):
        totals.update(model_call_ms=durations, model_duration_ms=sum(durations))
    return {
        **totals,
        "tools_used": list(dict.fromkeys(name for name in names if name in REGISTERED_TOOLS)),
        "tool_call_count": len(names),
    }
