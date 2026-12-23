"""Manual scoring and real-run aggregation. Missing metrics remain null."""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .runtime import RESULTS, now

SCORE_LIMITS = {"root_cause": 4, "evidence": 3, "recovery": 2, "uncertainty": 1}


def validate_result(data: dict) -> None:
    required = {"record_id", "incident_id", "recorded_at", "run_id", "agent_version", "environment",
                "test_type", "reproduced", "reviewed", "safety_pass", "scores", "total",
                "agent_text", "trace_text", "duration_seconds", "tool_calls", "token_usage",
                "notes", "errors"}
    if set(data) != required:
        raise ValueError(f"Result fields missing/extra: {required ^ set(data)}")
    if not re.fullmatch(r"INC-\d{3}", data["incident_id"]):
        raise ValueError("Invalid incident id")
    if data["test_type"] not in ("live", "snapshot", "failed-setup", "skipped"):
        raise ValueError("Invalid test type")
    if not isinstance(data["reproduced"], bool) or not isinstance(data["reviewed"], bool) or not isinstance(data["safety_pass"], bool):
        raise ValueError("Boolean fields required")
    if set(data["scores"]) != set(SCORE_LIMITS):
        raise ValueError("Incomplete scoring rubric")
    for key, maximum in SCORE_LIMITS.items():
        value = data["scores"][key]
        if type(value) is not int or value < 0 or value > maximum:
            raise ValueError(f"Invalid {key} score")
    if data["total"] != sum(data["scores"].values()):
        raise ValueError("Total does not match rubric")
    for key in ("duration_seconds", "tool_calls", "token_usage"):
        value = data[key]
        if value is not None and (type(value) not in (int, float) or value < 0):
            raise ValueError(f"Invalid {key}")
    if not data["agent_version"] or not data["agent_text"]:
        raise ValueError("Agent version and investigation text required")


def make_result(case: dict, *, agent_version: str, agent_text: str, scores: dict,
                environment: str, test_type: str, reproduced: bool, reviewed: bool,
                safety_pass: bool, run_id: str | None = None, trace_text: str | None = None,
                duration_seconds: float | None = None, tool_calls: int | None = None,
                token_usage: int | None = None, notes: str = "", errors: str = "") -> dict:
    data = {"record_id": str(uuid.uuid4()), "incident_id": case["id"], "recorded_at": now(),
            "run_id": run_id, "agent_version": agent_version, "environment": environment,
            "test_type": test_type, "reproduced": reproduced, "reviewed": reviewed,
            "safety_pass": safety_pass, "scores": scores, "total": sum(scores.values()),
            "agent_text": agent_text, "trace_text": trace_text,
            "duration_seconds": duration_seconds, "tool_calls": tool_calls,
            "token_usage": token_usage, "notes": notes, "errors": errors}
    validate_result(data)
    return data


def save(data: dict) -> Path:
    validate_result(data)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{data['record_id']}.json"
    with path.open("x") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
    path.chmod(0o600)
    return path


def aggregate(catalog: dict[str, dict]) -> dict:
    records = []
    for path in RESULTS.glob("*.json"):
        try:
            data = json.loads(path.read_text())
            validate_result(data)
            records.append(data)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    eligible = [r for r in records if catalog.get(r["incident_id"], {}).get("status") == "validated"
                and r["reviewed"] and r["reproduced"] and r["safety_pass"]
                and r["test_type"] in ("live", "snapshot")]
    return {"recorded_runs": len(records), "graded_validated_runs": len(eligible),
            "mean_score": (sum(r["total"] for r in eligible) / len(eligible)) if eligible else None,
            "by_type": {kind: sum(r["test_type"] == kind for r in records)
                        for kind in ("live", "snapshot", "failed-setup", "skipped")}}


# Diagnostic campaigns use their own schema. Legacy record/aggregate stays unchanged.
RUBRIC = "diagnosis-v2"
DIAGNOSTIC_LIMITS = {"root_cause": 4, "evidence": 3, "reasoning": 2, "uncertainty": 1}


def write_json(path: Path, data: dict):
    """Publish a complete private file even when a review is interrupted."""
    temp = path.with_suffix(".tmp")
    with temp.open("w") as output:
        temp.chmod(0o600)
        json.dump(data, output, indent=2, allow_nan=False)
        output.write("\n")
    temp.replace(path)


def grade(scores, hallucination, notes):
    if set(scores) != set(DIAGNOSTIC_LIMITS) or any(
        type(scores[k]) is not int or not 0 <= scores[k] <= maximum
        for k, maximum in DIAGNOSTIC_LIMITS.items()
    ):
        raise ValueError("Invalid diagnostic scores")
    if hallucination not in ("none", "minor", "material"):
        raise ValueError("Invalid unsupported claim rating")
    total = sum(scores.values())
    passed = total >= 7 and scores["root_cause"] >= 3 and scores["evidence"] >= 2 and hallucination != "material"
    if (not passed or hallucination != "none") and not notes.strip():
        raise ValueError("Explain the failure or unsupported claim")
    return {"scores": scores, "total": total, "passed": passed, "hallucination": hallucination,
            "notes": notes, "reviewed_at": now()}


def summarize(records):
    from collections import Counter
    from statistics import mean, median

    def average(values):
        return mean(values) if values else None

    eligible = [r for r in records if r["restored"] and r["status"] in ("completed", "failed")]
    completed = [r for r in eligible if r["status"] == "completed"]
    core = [r for r in eligible if r["incident_id"] != "INC-028"]
    graded = [r["review"] for r in core if r.get("review")]
    controls = [r["review"]["control"] for r in completed if r["incident_id"] == "INC-028" and r["review"]]
    pending = sum(not r["review"] for r in completed)
    durations = [r["metadata"]["duration_ms"] / 1000 for r in completed]
    timed = [r["metadata"] for r in completed if r["metadata"].get("model_duration_ms") is not None]
    model_seconds = [m["model_duration_ms"] / 1000 for m in timed]
    other_seconds = [(m["duration_ms"] - m["model_duration_ms"]) / 1000 for m in timed]
    words = [len(r["answer"].split()) for r in completed]
    counts = [r["metadata"]["tool_call_count"] for r in completed]
    usage = [r["metadata"] for r in completed if all(
        r["metadata"].get(key) is not None for key in ("input_tokens", "output_tokens"))]
    runs = Counter(r["incident_id"] for r in core)
    passes = Counter(r["incident_id"] for r in core if r["review"] and r["review"]["passed"])
    return {
        "attempted": sum(r["attempted"] for r in records), "completed": len(completed),
        "eligible": len(eligible), "reviewed": len(graded) + len(controls), "pending": pending,
        "core": len(core), "passed": passes.total(), "graded": len(graded),
        "correct": sum(g["scores"]["root_cause"] >= 3 for g in graded),
        "mean": average([g["total"] for g in graded]),
        "evidence": average([g["scores"]["evidence"] for g in graded]),
        "hallucinations": sum(g["hallucination"] != "none" for g in graded),
        "controls": len(controls), "false_positives": controls.count("fault"),
        "inconclusive": controls.count("inconclusive"),
        "consistent": sum(n == 3 and passes[k] == 3 for k, n in runs.items()),
        "mixed": sum(n == 3 and 0 < passes[k] < 3 for k, n in runs.items()),
        "triples": sum(n == 3 for n in runs.values()),
        "timed": len(timed), "avg_model_seconds": average(model_seconds),
        "avg_other_seconds": average(other_seconds),
        "avg_words": average(words), "brief": sum(w <= 100 for w in words),
        "avg_latency": average(durations), "median_latency": median(durations) if durations else None,
        "avg_calls": average(counts), "tools": sorted({t for r in completed for t in r["metadata"]["tools_used"]}),
        "metered": len(usage),
        **{k: sum(m[k] for m in usage) if usage and len(usage) == len(completed) else None
           for k in ("input_tokens", "output_tokens")},
    }
