"""Build the two-node AiOps ReAct investigation graph."""

from time import perf_counter

from langchain_core.messages import AIMessage
from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .factory import create_model
from .factory.model import DEFAULT_PROFILE, sanitize_model_reply
from .state import AgentState
from .tools import get_tools
from .authorization import AuthorizationContext


def create_graph(profile: str = DEFAULT_PROFILE) -> CompiledStateGraph:
    """Compile the agent/tool loop with a default limit of 16 graph steps.

    Override the limit with config={"recursion_limit": ...} on invoke/stream.
    LangGraph raises GraphRecursionError if the run does not finish in time.
    """
    tools = get_tools()
    llm = create_model(profile, tools=tools)
    registered = {tool.name: tool for tool in tools}

    def call_agent(state: AgentState) -> dict:
        previous_ids = {call["id"] for message in state["messages"] if isinstance(message, AIMessage)
                        for call in message.tool_calls}
        started = perf_counter()
        raw = llm.invoke(state)
        elapsed_ms = (perf_counter() - started) * 1000
        reply = sanitize_model_reply(raw, registered, previous_ids)
        # Locally measured pipeline time. The history guard strips it before the next turn.
        reply.response_metadata["model_duration_ms"] = elapsed_ms
        usage = raw.usage_metadata or {}
        if all(type(usage.get(k)) is int and usage[k] >= 0 for k in ("input_tokens", "output_tokens")):
            reply.usage_metadata = {
                "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
                "total_tokens": usage["input_tokens"] + usage["output_tokens"],
            }
        return {"messages": [reply]}

    builder = StateGraph(AgentState, context_schema=AuthorizationContext)
    builder.add_node("agent", call_agent)
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=False))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    return builder.compile().with_config({"recursion_limit": 16})
