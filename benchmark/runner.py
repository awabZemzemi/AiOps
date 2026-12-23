"""Sequential diagnostic campaigns against the local FastAPI and Kind deployment."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import httpx

from . import runtime
from .catalog import CATALOG, public_case
from .evaluation import RUBRIC, write_json
from .manifests import NS, build
from .safety import CONTEXT, SafetyError, check_budget, kube_json, namespace_state, preflight

CORE = tuple(f"INC-{i:03}" for i in range(1, 11))
CONTROL = "INC-028"
SUITES = {
    "smoke": (("INC-001", "INC-003", "INC-007"), 1),
    "baseline": ((*CORE, CONTROL), 1),
    "full": ((*CORE, CONTROL), 3),
}
OPERATOR = "bench_operator"


def plan(cases, selection, start_at=None):
    if selection in SUITES:
        ids, rounds = SUITES[selection]
    elif selection in (*CORE, CONTROL):
        ids, rounds = (selection,), 1
    else:
        raise SafetyError("Select a core incident, INC-028, or a named suite")
    if start_at is not None:
        if selection != "baseline" or start_at not in ids:
            raise SafetyError("--start-at requires a baseline incident and --suite baseline")
        ids = ids[ids.index(start_at):]
    for key in ids:
        case = cases[key]
        if case["mode"] != "live-light" or (key != CONTROL and case["blocked_by_agent_capability"]):
            raise SafetyError(f"{key} is unavailable for diagnosis")
        check_budget(build(case), key)
    return {"suite": selection, "context": CONTEXT, "namespace": NS, "incidents": list(ids),
            "rounds": rounds, "planned": len(ids) * rounds}


def question(case):
    public = public_case(case)
    instruction = ("Report the observable health and any limitations." if case["id"] == CONTROL
                   else "Investigate the issue and explain the root cause with supporting evidence.")
    return {"namespace": NS, "message": f'In namespace {NS}, {public["message"]} {instruction}'}


def client():
    url = os.getenv("AIOPS_BENCH_URL", "http://127.0.0.1:8005").rstrip("/")
    if not re.fullmatch(r"https?://(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?", url):
        raise SafetyError("AIOPS_BENCH_URL must point to a local FastAPI server")
    return httpx.Client(base_url=url, trust_env=False, timeout=15)


def password():
    value = os.getenv("AIOPS_BENCH_PASSWORD", "")
    if len(value) < 12:
        raise SafetyError("Set AIOPS_BENCH_PASSWORD to the benchmark operator password (12+ characters)")
    return value


def prepare(cases, confirm):
    """Create only the dedicated namespace and optional operator. RBAC stays manual."""
    preflight(build(cases["INC-001"]), "INC-001")
    token = os.getenv("AIOPS_BENCH_ADMIN_TOKEN")
    if token:
        password()
    print(f"Prepare {NS} on {CONTEXT}. Create {OPERATOR} via Admin API: {bool(token)}")
    confirm("prepare", NS)
    runtime.ensure_namespace()
    if token:
        with client() as api:
            response = api.post("/users", headers={"Authorization": f"Bearer {token}"}, json={
                "username": OPERATOR, "password": password(), "role": "operator", "allowed_namespaces": [NS]})
            if response.status_code != 409:
                response.raise_for_status()
            login(api)
    print("Review and apply the read-only grant for the backend ServiceAccount before running.")


def login(api):
    response = api.post("/auth/token", data={"username": OPERATOR, "password": password()})
    response.raise_for_status()
    auth = response.json()
    api.headers["Authorization"] = "Bearer " + auth["access_token"]
    identity = api.get("/auth/me").raise_for_status().json()
    if (identity["username"] != OPERATOR or identity["role"] != "operator"
            or identity["allowed_namespaces"] != [NS]):
        raise SafetyError(f"Expected {OPERATOR} restricted to {NS}")
    return time.monotonic() + auth["expires_in"] - 30


def prices():
    values = {}
    for key in ("input", "output"):
        raw = os.getenv(f"AIOPS_BENCH_{key.upper()}_USD_PER_MILLION")
        if raw:
            value = float(raw)
            if not math.isfinite(value) or value < 0:
                raise ValueError("Prices must be finite and nonnegative")
            values[key] = value
    return values if len(values) == 2 else None


def metadata(cases, schedule, rates):
    from agent.factory.model import DEFAULT_PROFILE, PROFILES

    profile = PROFILES[DEFAULT_PROFILE]

    def git(*args):
        try:
            return subprocess.check_output(["git", *args], cwd=CATALOG.parent,
                                           stderr=subprocess.DEVNULL, text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    changes = git("status", "--porcelain")
    prompts = [profile["system_prompt"], *[question(cases[key]) for key in schedule["incidents"]]]
    return {
        **schedule, "created": runtime.now(), "rubric": RUBRIC, "usd_per_million": rates,
        "model": profile["model"], "provider": "Wiro", "agent_version": os.getenv("AIOPS_BENCH_VERSION", "local"),
        "git_revision": git("rev-parse", "HEAD"), "dirty": bool(changes) if changes is not None else None,
        "prompt_hash": hashlib.sha256(json.dumps(prompts, sort_keys=True).encode()).hexdigest(),
        "catalog_hash": hashlib.sha256(CATALOG.read_bytes()).hexdigest(),
        "kubernetes": kube_json("version")["serverVersion"]["gitVersion"],
        "cases": {key: cases[key] for key in schedule["incidents"]},
    }


def verify(case, run_id):
    deadline = time.monotonic() + 180
    while True:
        observed = runtime.observe(case)
        if observed["run_id"] != run_id:
            raise SafetyError("Incident changed during verification")
        remaining = deadline - time.monotonic()
        if observed["reproduced"] or remaining <= 0:
            return observed
        time.sleep(min(5, remaining))


def investigate(api, record):
    from backend.investigations.schemas import InvestigateResponse
    record["status"] = "failed"
    try:
        response = api.post("/agent/investigate", json=record["request"], timeout=180)
        code = record["http_status"] = response.status_code
        if code in (401, 403):
            raise SafetyError("Investigation authorization failed")
        try:
            result = InvestigateResponse.model_validate_json(response.content)
        except ValueError:
            record["error"] = f"Invalid investigation response (HTTP {code})"
            return
        record.update(investigation_id=str(result.investigation_id), metadata=result.metadata.model_dump(),
                      answer=result.answer)
        if code == 200 and result.status == "completed" and result.answer.strip():
            record["status"] = "completed"
        else:
            record["error"] = f"Investigation failed (HTTP {code})" + (f" · {result.answer}" if result.status == "failed" else "")
    except httpx.RequestError as error:
        record["error"] = type(error).__name__


def attempt(api, case, path, number, expires):
    record = {"incident_id": case["id"], "round": number, "started": runtime.now(),
              "request": question(case), "status": "setting_up", "review": None,
              "attempted": False, "restored": False}
    write_json(path, record)
    try:
        run_id = record["run_id"] = runtime.activate(case)["run_id"]
        write_json(path, record)
        observed = verify(case, run_id)
        record["capture"] = runtime.capture(case, observed).name
        if not observed["reproduced"]:
            record["status"] = "setup_failed"
            record["error"] = "Fault or control not verified within 180 seconds"
            return expires
        if time.monotonic() >= expires:
            expires = login(api)
        # Confirm FastAPI sees the same Pod instance as the injector.
        evidence = api.get(f"/api/v1/pods/{NS}/api/evidence", params={"tail_lines": 1}).raise_for_status().json()
        if (evidence.get("pod", {}).get("uid") != observed["pod"]["uid"]
                or any(e.get("status") in (401, 403) and e.get("operation") != "metrics"
                       for e in evidence.get("collection_errors", []))):
            raise SafetyError("Backend cannot read this incident. Check agent credentials and grant")
        record.update(attempted=True, status="in_progress")
        write_json(path, record)
        investigate(api, record)
        write_json(path, record)
        return expires
    except (Exception, KeyboardInterrupt) as error:
        record.update(status="aborted", error=type(error).__name__)
        raise
    finally:
        try:
            if record.get("run_id"):
                restoration = runtime.cleanup(case, expected_run=record["run_id"])
                record.update(restored=True, restoration=Path(restoration["restoration_capture"]).name)
        except (Exception, KeyboardInterrupt) as error:
            record.update(status="cleanup_failed", error=type(error).__name__)
            raise SafetyError(f"Cleanup failed. Check status and run down {case['id']} before continuing") from error
        finally:
            record["finished"] = runtime.now()
            write_json(path, record)


def run(cases, selection, dry_run, confirm, start_at=None):
    schedule = plan(cases, selection, start_at)
    print(json.dumps(schedule, indent=2))
    if dry_run:
        return
    preflight(build(cases[schedule["incidents"][0]]), schedule["incidents"][0])
    if not namespace_state():
        raise SafetyError("Run prepare and configure the read-only grant first")
    rates = prices()
    with client() as api:
        api.get("/health").raise_for_status()
        expires = login(api)
        info = metadata(cases, schedule, rates)
        print(f"API {api.base_url} | {info['model']} | Deploy, investigate and clean up each case in order.")
        confirm("run", selection)
        campaign = time.strftime("%Y%m%d-%H%M%S") + "-qwen4-" + uuid4().hex[:8]
        folder = runtime.RESULTS / "campaigns" / campaign
        folder.mkdir(mode=0o700, parents=True)
        print(f"Campaign {campaign}", flush=True)
        write_json(folder / "campaign.json", info)
        for number in range(1, schedule["rounds"] + 1):
            for key in schedule["incidents"]:
                print(f"Round {number}: {key}", flush=True)
                expires = attempt(api, cases[key], folder / f"{key}-run-{number}.json", number, expires)
        return campaign
