"""Local, resumable diagnostic review and per-campaign Markdown reporting."""
import json
import re
from pathlib import Path

from . import runtime
from .evaluation import DIAGNOSTIC_LIMITS, RUBRIC, grade, summarize, write_json
from .runner import CONTROL


def load(campaign):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", campaign):
        raise ValueError("Invalid campaign ID")
    folder = runtime.RESULTS / "campaigns" / campaign
    info = json.loads((folder / "campaign.json").read_text())
    if info["rubric"] != RUBRIC:
        raise ValueError("Unsupported campaign rubric")
    files = {}
    for number in range(1, info["rounds"] + 1):
        for key in info["incidents"]:
            path = folder / f"{key}-run-{number}.json"
            if path.exists():
                data = json.loads(path.read_text())
                if data["incident_id"] != key or data["round"] != number:
                    raise ValueError("Result does not match planned investigation")
                files[path] = data
    return folder, info, files


def choose(prompt, options):
    while True:
        value = input(f"{prompt} ({'/'.join(options)}): ").strip().lower()
        if value in options:
            return value


def show_evidence(record):
    """Keep the checklist short and provide paths to both full captures."""
    for field in ("capture", "restoration"):
        path = runtime.RESULTS / "captures" / Path(record[field]).name
        data = json.loads(path.read_text())
        if data["incident_id"] != record["incident_id"] or data["run_id"] != record["run_id"]:
            raise ValueError("Capture belongs to a different incident or run")
        print(path)
        if field == "restoration":
            if data["owned_resources_remaining"] or data["active_marker_remaining"]:
                raise ValueError("Cleanup evidence is incomplete")
            print("Cleanup verified", data["restored_at"])
            continue
        if not data["observation"]["reproduced"]:
            raise ValueError("Incident was not reproduced")
        print("Observation", json.dumps(data["observation"]))
        print("Resources", json.dumps(data["pods"]["api"]["resources"]))
        for event in data["events"]:
            print("Event", event["reason"], event["message"])
        for group in ("logs", "previous_logs"):
            if text := data.get(group, {}).get("api"):
                print(group, text)


def review(campaign):
    _, info, files = load(campaign)
    for path, record in files.items():
        if record["status"] != "completed" or not record["restored"] or record["review"]:
            continue
        key = record["incident_id"]
        case = info["cases"][key]
        print(f"\n{key} · round {record['round']}\n{record['request']['message']}\n{record['answer']}")
        show_evidence(record)
        print("Expected", case["ground_truth"], *case["evidence"], sep="\n")
        if key in ("INC-008", "INC-009"):
            print("Accept the scheduling constraint family when events do not distinguish selector and affinity.")
        if key == CONTROL:
            print("Judge observable Pod health only. An unsupported end-to-end guarantee is inconclusive.")
            verdict = choose("Healthy, invented fault or inconclusive?", ["healthy", "fault", "inconclusive"])
            record["review"] = {"control": verdict, "notes": input("Notes: "), "reviewed_at": runtime.now()}
        else:
            print("Cause: wrong / symptom / category / minor omission / precise")
            print("Evidence: missing or invented / vague / relevant / sufficient")
            print("Reasoning: missing / partial / clear. Uncertainty: unsupported / calibrated.")
            scores = {criterion: int(choose(criterion, [str(n) for n in range(limit + 1)]))
                      for criterion, limit in DIAGNOSTIC_LIMITS.items()}
            flag = choose("Invented factual claims", ["none", "minor", "material"])
            while True:
                try:
                    record["review"] = grade(scores, flag, input("Review notes: "))
                    break
                except ValueError as error:
                    print(error)
        write_json(path, record)
    return report(campaign)


def ratio(n, d):
    return f"{n}/{d} ({n/d:.1%})" if d else "—"


def value(n):
    return f"{n:.2f}" if n is not None else "—"


def report(campaign):
    folder, info, files = load(campaign)
    rows = list(files.values())
    s = summarize(rows)
    excluded = len(rows) - s["eligible"]
    deployed = [r for r in rows if r.get("run_id")]
    provisional = len(rows) != info["planned"] or excluded or s["pending"]
    lines = [
        f"# Diagnostic benchmark · {campaign}", "",
        "**Provisional**" if provisional else "**Complete**",
        f" · {info['suite']} · {info['provider']} / {info['model']} · {info['agent_version']} · {info['rubric']}",
        "", f"Git revision `{info['git_revision']}` (dirty tree {info['dirty']}). Kubernetes {info['kubernetes']}.",
        f"Prompt hash `{info['prompt_hash']}` · catalog hash `{info['catalog_hash']}`", "",
        f"Planned {info['planned']} · started {len(rows)} · attempted {s['attempted']} · "
        f"completed {s['completed']} · reviewed {s['reviewed']} · pending {s['pending']} · excluded {excluded}.",
        "", "| Metric | Result |", "|---|---:|",
        f"| Diagnostic success | {ratio(s['passed'], s['core']) if not s['pending'] else 'Pending review'} |",
        f"| Mean score / 10 | {value(s['mean'])} |",
        f"| Correct cause | {ratio(s['correct'], s['graded'])} |",
        f"| Mean evidence / 3 | {value(s['evidence'])} |",
        f"| Invented claims | {ratio(s['hallucinations'], s['graded'])} |",
        f"| Cleanup verified | {ratio(sum(r['restored'] for r in deployed), len(deployed))} |",
        f"| Completion | {ratio(s['completed'], s['eligible'])} |",
        f"| Healthy false positives | {ratio(s['false_positives'], s['controls'])} |",
        f"| Inconclusive controls | {s['inconclusive']} |",
        f"| Passed all three rounds | {ratio(s['consistent'], s['triples']) if s['triples'] and not s['pending'] else '—'} |",
        f"| Mixed pass/fail across rounds | {ratio(s['mixed'], s['triples']) if not s['pending'] else '—'} |",
        f"| Mean answer length (words) | {value(s['avg_words'])} |",
        f"| Answers within 100 words | {ratio(s['brief'], s['completed'])} |",
        f"| Investigations with model timing | {ratio(s['timed'], s['completed'])} |",
        f"| Mean model / other seconds | {value(s['avg_model_seconds'])} / {value(s['avg_other_seconds'])} |",
        f"| Mean / median seconds | {value(s['avg_latency'])} / {value(s['median_latency'])} |",
        f"| Mean tool calls | {value(s['avg_calls'])} |",
        f"| Metered completions | {ratio(s['metered'], s['completed'])} |",
        "", "Tools used · " + (", ".join(s["tools"]) or "—"), "",
    ]
    if s["timed"]:
        lines += ["Model time covers all model calls including prompt processing, network and provider wait. "
                  "Other time covers tool execution and remaining API work on those same investigations.", ""]
    rates = info["usd_per_million"]
    if s["input_tokens"] is not None:
        lines.append(f"Completed investigations used {s['input_tokens']} input and {s['output_tokens']} output tokens.")
    if rates and s["input_tokens"] is not None:
        cost = sum(s[k + "_tokens"] * rates[k] for k in rates) / 1_000_000
        lines.append(f"Estimated cost for completed investigations only · USD {cost:.6f}.")
    else:
        lines.append("Estimated cost unavailable.")
    if rates:
        lines.append(f"USD per million tokens · input {rates['input']}, output {rates['output']}.")
    lines += ["", "## Scenario results", "",
              "Each reviewed run shows score and outcome. Unavailable values appear as —.", "",
              "| Incident | " + " | ".join(f"Run {i+1}" for i in range(info["rounds"])) + " | Mean | Pass rate |",
              "|" + "---|" * (info["rounds"] + 3)]
    for key in info["incidents"]:
        group = {r["round"]: r for r in rows if r["incident_id"] == key}
        cells = []
        for i in range(1, info["rounds"] + 1):
            row = group.get(i)
            if not row:
                cells.append("—")
            elif g := row["review"]:
                cells.append(g["control"] if key == CONTROL else f"{g['total']} {'pass' if g['passed'] else 'fail'}")
            else:
                cells.append("pending" if row["status"] == "completed" else row["status"])
        part = summarize(list(group.values()))
        rate = ratio(part["passed"], part["core"]) if not part["pending"] else "—"
        lines.append("| " + " | ".join([key, *cells, value(part["mean"]), rate]) + " |")
    lines += ["", "## Investigation details", "",
              "| Saved record | Scenario | Total s | Model s | Words | Tool calls | Input | Output | Cleanup |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for path, r in files.items():
        meta = r.get("metadata", {})
        seconds = value(meta["duration_ms"] / 1000) if "duration_ms" in meta else "—"
        model_ms = meta.get("model_duration_ms")
        model_time = value(model_ms / 1000) if model_ms is not None else "—"
        words = len(r["answer"].split()) if r["status"] == "completed" else "—"
        title = info["cases"][r["incident_id"]]["title"]
        lines.append(f"| [{path.stem}]({path.name}) | {title} | {seconds} | {model_time} | "
                     f"{words} | {meta.get('tool_call_count', '—')} | "
                     f"{meta.get('input_tokens') if meta.get('input_tokens') is not None else '—'} | "
                     f"{meta.get('output_tokens') if meta.get('output_tokens') is not None else '—'} | "
                     f"{'verified' if r['restored'] else 'unconfirmed'} |")
    lines += ["", "## Failures and review notes", ""]
    for r in rows:
        note = r.get("error") or (r["review"] or {}).get("notes")
        if note:
            lines.append(f"- {r['incident_id']} round {r['round']} · {note}")
    if not lines[-1]:
        lines.append("No failure explanations or review notes recorded.")
    lines += ["", "## Deferred cases", "",
              "- INC-011 through INC-018 need additional evidence tools for a fair comparison.",
              "- INC-019 through INC-027, INC-029 and INC-030 have no runnable implementation.",
              "- INC-028 tests observable Pod health only. The agent cannot verify end-to-end availability."]
    lines += ["", "Scores describe verified runs in this campaign. Catalog validation is a separate human decision.",
              "Compare campaigns with matching cases, rounds and rubric. Three repetitions give limited precision."]
    target = folder / "report.md"
    target.write_text("\n".join(lines) + "\n")
    target.chmod(0o600)
    return target
