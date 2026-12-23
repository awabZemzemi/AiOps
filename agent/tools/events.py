"""LangChain adapter for the existing bounded Kubernetes event collector."""

from langchain.tools import ToolRuntime, tool
from agent.authorization import AuthorizationContext
from langchain_core.messages import ToolMessage

from ._common import COLLECTOR_ERRORS, collector_failure, observation_message, require_tool_namespace
from diagnostic_service.tools.kubernetes_events import collect_kubernetes_events
from diagnostic_service.tools.pod_information import collect_pod_information


@tool
def get_events(namespace: str, pod_name: str, runtime: ToolRuntime[AuthorizationContext]) -> ToolMessage:
    """Read up to 100 Kubernetes events associated with the supplied Pod.

    Use to investigate scheduling, image pulls, probes, or restart problems.
    Supply a namespace and exact Pod name from get_pod_info evidence.
    Events are restricted to the current Pod instance by UID.
    An empty result is valid; API errors and truncation are reported separately.
    This tool is read-only.
    """
    require_tool_namespace(runtime, namespace)
    try:
        pod = collect_pod_information(namespace, pod_name)["pod"]
        uid = pod.get("uid")
        if (pod.get("name") != pod_name or pod.get("namespace") != namespace
                or not isinstance(uid, str) or not uid.strip()):
            raise ValueError("Cannot resolve current Pod identity")
        evidence = collect_kubernetes_events(namespace, pod_name, pod_uid=uid)
    except COLLECTOR_ERRORS as error:
        return collector_failure(runtime, "get_events", namespace, error, pod_name=pod_name)
    return observation_message(runtime, "get_events", namespace, {"evidence": evidence}, pod_name=pod_name)
