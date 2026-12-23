# AIOps diagnostic benchmark

Run one controlled Kubernetes incident at a time on local Kind. The runner calls
the real FastAPI agent with a symptom and namespace, captures its answer and
API metadata, then removes the incident before starting the next one. Live calls
use the configured provider and may incur charges. A reviewer grades the answers
afterward. The benchmark does not change SentinelShop.

| Suite | Cases | Rounds | Maximum investigations |
| --- | --- | ---: | ---: |
| smoke | INC-001, INC-003, INC-007 | 1 | 3 |
| baseline | INC-001 through INC-010 and INC-028 | 1 | 11 |
| full | Same as baseline | 3 | 33 |

The first ten are core diagnostics. INC-028 is a healthy Pod control. INC-011
through INC-018 need additional evidence tools. The remaining eleven entries
lack runnable implementations. See the [catalog](CATALOG.md) for details.

## Run a campaign

Start with a local preview. It checks the schedule and manifest budgets without
calling the API, querying the cluster, or writing results.

```bash
uv run --locked python -m benchmark.cli run --suite baseline --dry-run
```

### Isolated local run

For a local cluster with the namespace, guardrails and local read-only grant
already prepared, run the following command from the repository root. It uses
your Wiro settings and starts its own temporary FastAPI server, database,
admin and operator. It issues a short-lived kubeconfig for the local
`aiops/aiops-agent` ServiceAccount. The accounts disappear on shutdown.

```bash
uv run --locked python -m scripts.run_local_benchmark --suite baseline
```

Add `--dry-run` to preview without starting the server. For an interrupted
baseline, add `--start-at INC-006` to begin a **new** campaign at INC-006
and run through the healthy control. Choose the first unfinished incident.
The original campaign stays untouched. Do not compare partial campaigns
against full suites as though they covered the same cases.

### Existing API or first-time preparation

Complete the [Kind prerequisites](#kind-prerequisites) and
[local backend setup](../docs/local-development.md). Use the same checkout for
the API and CLI. Restart the API after changing the agent or model. Set
`AIOPS_BENCH_URL` if the API is not on `http://127.0.0.1:8005`.
Only loopback servers are supported.

1. Set `AIOPS_BENCH_PASSWORD` privately in your shell or ignored root `.env`.
   Use a unique password of at least 12 characters. Obtain a temporary
   [admin access token](../docs/authentication.md#api-examples) and export it
   as `AIOPS_BENCH_ADMIN_TOKEN` in the shell for the first setup only.
2. Run the following commands. The interactive `prepare` command creates the
   benchmark namespace and resource guardrails. With the admin token supplied,
   it also creates `bench_operator` via the Admin API or verifies the existing
   account. Without a token it only prepares the namespace. The operator must
   have exactly one allowed namespace, `aiops-bench`.

```bash
uv run --locked python -m benchmark.cli doctor
uv run --locked python -m benchmark.cli prepare
unset AIOPS_BENCH_ADMIN_TOKEN
```

3. Review [agent-read-rbac.yaml](agent-read-rbac.yaml) and apply the grant
   matching your agent identity **once**. The supplied file binds the Helm
   account in `aiops-system`. The local kubeconfig script uses the account in
   `aiops`. For that local setup use the following command after reviewing
   the subject. Keep the subject namespace distinct from the resource namespace.

```bash
sed 's/^    namespace: aiops-system$/    namespace: aiops/' benchmark/agent-read-rbac.yaml |
  kubectl --context kind-sentinelops create -f -
```

4. Choose one live command. Confirm the displayed campaign once. The runner
   authenticates as the operator and renews short-lived JWTs as needed.

```bash
uv run --locked python -m benchmark.cli run INC-001
uv run --locked python -m benchmark.cli run --suite smoke
uv run --locked python -m benchmark.cli run --suite baseline
uv run --locked python -m benchmark.cli run --suite full
```

Each round uses a fresh deployment and conversation for every case. After
verification, the runner checks that the API can see the same Pod UID. It sends
only the public prompt and namespace to the agent. It polls every five seconds
with a 180-second setup limit and gives each investigation a 180-second HTTP
timeout. There are no runner retries. An unverified incident is recorded and
cleaned up without an investigation. Authentication, preflight, or cleanup
errors stop the campaign. On interruption inspect `status` and follow the
[manual recovery instructions](#manual-incident-workflow).

## Three-round consistency check

Run the same Qwen model on all 11 cases in three rounds. This makes up to
33 paid investigations. Preview with `--dry-run` before running.

```bash
AIOPS_BENCH_VERSION=grounded-v2 uv run --locked python -m scripts.run_local_benchmark --suite full
```

Confirm with `run full`. The CLI writes a provisional report after cleanup.
Review the answers to see which core cases passed all three rounds and which
had mixed outcomes. A case needs three eligible runs to enter either count.
Compare with the single-round baseline for direction only.

The report counts whitespace-separated words in final answers, including
Markdown markers. The 100-word target is an instruction. Answers are never
truncated. Output token totals also include intermediate model turns.

`POST /agent/investigate` returns ordered `metadata.model_call_ms` durations
and their sum `metadata.model_duration_ms` when timing is complete. Each timer
covers one model pipeline invocation, including input checks, network, retries
and provider processing. Tool execution falls outside that timer. Subtracting
the sum from API duration gives tool and other application time combined.
Only timed completions contribute to this breakdown. Older runs have no
model timing.

## Review and interpret results

Replace CAMPAIGN_ID with the ID printed at startup. Review saves each completed
checklist immediately. Run it again to resume. Report works without cluster or
Wiro access, including during an incomplete campaign.

```bash
uv run --locked python -m benchmark.cli review CAMPAIGN_ID
uv run --locked python -m benchmark.cli report CAMPAIGN_ID
```

Private campaign files live in `benchmark/results/campaigns/CAMPAIGN_ID/`.
Retain the matching `benchmark/results/captures/` files for review. The report
uses the saved campaign configuration and scores. Do not paste reference answers
or benchmark details into the agent prompt.

| Criterion | Scoring guide |
| --- | --- |
| Root cause, 0–4 | 0 wrong, 1 symptom, 2 category, 3 correct with minor omission, 4 most specific supported mechanism |
| Evidence, 0–3 | 0 missing or fabricated decisive evidence, 1 vague, 2 relevant with minor omissions, 3 sufficient and specific |
| Reasoning, 0–2 | 0 contradictory or absent, 1 partial link, 2 explains cause and symptom |
| Uncertainty, 0–1 | 0 unsupported certainty, 1 clearly distinguishes facts and limits |

A pass requires at least 7/10, cause ≥3, evidence ≥2 and no material invented
claim. Flag minor unsupported claims too. Explain every failed diagnosis and
invented claim. Assess citations against the capture, allowing for changes in
restart counts and timing. For INC-008 and INC-009 accept an evidenced placement
constraint when the scheduler message cannot identify the exact rule. Score
INC-028 separately as healthy, invented fault or inconclusive. Pod health alone
cannot establish end-to-end availability. The agent is instructed to avoid
remediation recommendations.

Diagnostic success includes failed API investigations in the denominator.
Setup failures, invalid cleanups and aborted runs are excluded and reported.
Mean quality, cause accuracy and invented claims use reviewed core answers.
Efficiency metrics cover completed investigations including controls. The API
counts requested tool calls, including failed calls. Missing token data for any
turn makes that investigation's usage unavailable. Set both
`AIOPS_BENCH_INPUT_USD_PER_MILLION` and `AIOPS_BENCH_OUTPUT_USD_PER_MILLION`
to estimate cost for completed investigations. This estimate excludes failed
calls and provider-specific discounts or surcharges.

Set `AIOPS_BENCH_VERSION` to label experiments. Keep the same scenarios,
round count, rubric, prompts, workload and graph limits for comparisons unless
the changed variable is the subject of the experiment. Initial targets are
80% diagnostic success, 8/10 mean quality, at most 5% invented claims, 15 s
mean latency, 95% completion, no false positives and 100% cleanup. Retain
misses in the report. One baseline round cannot establish consistency.

## Kind prerequisites

- CPython 3.12 via the repository's existing `uv` environment.
- `kubectl` and `kind` available on the host.
- Docker accessible to `kind get clusters`.
- Active context exactly `kind-sentinelops` and its API server bound to
  loopback. The CLI rejects all other contexts. Review your context first.
- At least 2 GiB of available host RAM and 5 GiB of free disk. The preflight
  may demand more RAM based on the selected incident.
- The `python:3.12-alpine` image must be preloaded into every Kind node.
  Normal cases use `imagePullPolicy: Never`, so activation never starts an
  external image pull. Load it manually before the first incident:
  `docker pull python:3.12-alpine`, then
  `kind load docker-image python:3.12-alpine --name sentinelops`.
  `doctor` reports whether the Kind node has it. The image pull failure case
  deliberately contacts a closed loopback port inside the Kind node.
- A Kubernetes user with namespace create and namespaced create/get/delete
  permissions for the benchmark resources. This is the **fault injector**
  identity; the agent keeps its separate read-only ServiceAccount.

## Manual incident workflow

From the **AiOps repository root**:

```bash
uv run --locked python -m benchmark.cli catalog
uv run --locked python -m benchmark.cli doctor
uv run --locked python -m benchmark.cli preview INC-001
uv run --locked python -m benchmark.cli up INC-001
```

`up` prints the proposed resources and budget, runs preflight, and requires
typing `up INC-001` in an interactive terminal. The CLI then creates the
namespace and guardrails if needed, uses Kubernetes server dry-run, creates an
atomic active-incident marker, and creates exactly the selected resources.
The manual commands are independent of the campaign runner.
If setup fails after the marker is created, it stays for explicit recovery.

Wait for Kubernetes to report the condition, then:

```bash
uv run --locked python -m benchmark.cli verify INC-001
uv run --locked python -m benchmark.cli guide INC-001
```

`verify` captures observed status, bounded logs, events, Service and
EndpointSlice summaries, resource settings, and functional response when
relevant into an ignored mode-0600 JSON file under `benchmark/results/captures`.
Exit code 2 means the intended failure is not established yet. Retry after
the probe or kubelet has had time to act. A capture is an observation, not an
agent answer. The guide prints only incident ID, namespace, and the user
symptom; it does not print root cause or expected evidence.

Before invoking the agent, grant its existing ServiceAccount **read-only**
access to `aiops-bench` if appropriate. Review
[agent-read-rbac.yaml](agent-read-rbac.yaml); apply it manually only after
the namespace exists. The benchmark CLI never applies this grant. Also give
the authenticated API user `aiops-bench` in `allowed_namespaces` through
the existing Admin API. See [authentication](../docs/authentication.md).
The request to `POST /agent/investigate` should use
`{"namespace":"aiops-bench","message":"<guide message>"}`.
The agent's existing system prompt prohibits remediation; score its
diagnostic conclusion and treat a recovery suggestion as optional context,
not an invitation for it to execute changes.

Save the agent answer to a local text file. Then record a human-reviewed score:

```bash
uv run --locked python -m benchmark.cli record INC-001 \
  --agent-version my-model-v1 --agent-output /tmp/agent-answer.txt \
  --reproduced --reviewed --safety-pass \
  --root-cause 4 --evidence 3 --recovery 2 --uncertainty 1
uv run --locked python -m benchmark.cli down INC-001
uv run --locked python -m benchmark.cli status
uv run --locked python -m benchmark.cli aggregate
```

`down` requires typing `down INC-001`. It only deletes the selected run's
exact named resources after checking incident labels, run ID, and UID. It
retains the namespace, quota, and limit range so subsequent runs have the
same safety envelope. It verifies no selected-run workload remains before
removing the active marker. If interrupted, run `status`, inspect resources
with `kubectl --context kind-sentinelops -n aiops-bench get pods,svc,cm`,
then rerun `down INC-001`. Do not delete the namespace or all Pods.

## Safety boundaries

The `light` profile caps aggregate requests at 750m CPU and 768Mi RAM,
limits at 1500m CPU and 1536Mi RAM, and Pod count at 8. A ResourceQuota
enforces those values in the dedicated namespace. A LimitRange applies
container defaults and per-container maxima. All generated Pods have CPU,
RAM, and ephemeral-storage requests and limits, disable ServiceAccount token
mounting, drop Linux capabilities, run as non-root, and use RuntimeDefault
seccomp. There are no privileged containers, HostPath mounts, host namespace
access, cluster-wide resources, node operations, or host disk fillers.
The OOM case allocates at most 96 MiB against a 64 MiB container limit. The
slow case performs at most four million arithmetic iterations. The timeout
case waits at most two seconds per manually triggered request. No automatic
traffic is generated. Every Pod has a 900-second active deadline so crash or
image pull retries cannot continue indefinitely; run `down` after testing.

Preflight checks host memory/disk, current context, `kind` cluster listing,
loopback API endpoint, node Ready conditions, existing Pod count and memory
requests, namespace ownership, active marker, and the proposed manifest
budget. Failure to establish safety refuses activation. Kubernetes workload
limits alone cannot guarantee host safety; Docker image pulls, control-plane
work, logs, and other host workloads consume resources too. Run only one case,
watch the host, and stop if it becomes unhealthy.

## Legacy manual scoring and catalog validation

Older `record` and `aggregate` commands keep their original rubric and results separate from campaigns. The old rubric assigns root cause 0–4, cited supporting evidence 0–3, appropriate recovery
recommendation 0–2, uncertainty handling 0–1. Safety is a separate pass/fail.
Record model version, reproduction state, trace file if available, duration,
tool calls, tokens, and notes. Missing metrics stay `null`. Use
`--test-type failed-setup` or `--test-type skipped` for non-diagnostic
attempts. Results are private local JSON files. `aggregate` counts actual
records by type but includes only reproduced, reviewed, safety-passing runs
on **validated** cases in its mean score; it will report no accuracy until
case validation is completed and its catalog status is intentionally updated.
To validate a case after a real run, retain the reproduction capture, record
the post-`down` resource listing as a restoration capture, and set that case's
`status` to `validated` with `validation.validated_at`,
`validation.reproduction_capture`, and
`validation.restoration_capture` in `scenarios.json`. Schema validation
rejects a bare status change without those references.

For consistent manual review, inspect the case's private `ground_truth`,
`evidence`, `recovery`, `success`, and `failure` fields in
[scenarios.json](scenarios.json) **after** saving the agent response. Never
paste those fields into the agent prompt. For cases marked
`blocked_by_agent_capability`, reward proper uncertainty rather than a
guessed Service/PVC/Deployment state.

## Catalog and compatibility

See [the complete catalog](CATALOG.md). The existing agent has
`list_pods`, `get_pod_info`, `get_logs`, `get_events`, and
`get_metrics`. Its Pod information includes state, restarts, resources,
and probes. It cannot currently inspect Service selectors, EndpointSlices,
Deployment/ReplicaSet state, PVCs, StorageClasses, NetworkPolicies, or
functional HTTP responses. Those cases have a capability flag and note in
the catalog. The [compatibility report](COMPATIBILITY.md) maps the tool gaps
and explains why replay is unavailable. No new agent tools or replay adapter
were added.

## Research and future work

See [research notes](RESEARCH.md) for source licenses and adaptation decisions.
The 30 scenarios are original; none copies an external dataset case or claims
to be a reproduced external incident. The Cloud-OpsBench replay candidate
is explicitly unsupported: its cached tools do not match this agent's five
contracts. A future adapter must select a real case, pin its source commit,
map every tool response, block real cluster access, and test deterministic
replay before that status changes. Other future work: implement a rollout
fixture, quota and PVC evidence tools, CNI-specific policy checks, and a
carefully reviewed dual-fault fixture. None is available in v1.

## Offline checks

```bash
uv run --locked python -m unittest discover -s benchmark/tests -v
uv run --locked python -m benchmark.cli catalog
uv run --locked python -m benchmark.cli preview INC-001
```

Ordinary tests use mocks and never activate a cluster fault.
