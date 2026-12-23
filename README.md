# AIOps

AIOps is an LLM-assisted Kubernetes diagnostic system that helps operators investigate unhealthy Pods. You can retrieve Pod status, logs, events, and metrics directly, or ask an AI agent to investigate a problem and explain its possible causes.

The agent provides evidence-backed findings and suggests next steps. It does not modify the cluster or execute remediation. The operator remains in control of any changes.

## Architecture

```mermaid
flowchart TB
    Operator["Operator"] -->|HTTP Request| API["FastAPI API"]

    API --> Auth["Authentication & Authorization"]

    Auth -->|Direct diagnostics| Collectors["Evidence Collectors / Diagnostic Tools"]
    Auth -->|Investigation request + scoped context| Agent["LangGraph Investigation Agent"]

    Agent -->|Authorized tool calls| Collectors

    Collectors <-->|Read-only requests| K8s["Kubernetes API<br/>Restricted ServiceAccount + RBAC"]

    Collectors -->|Structured evidence| API
    Collectors -->|Validated & sanitized evidence| Agent

    Agent -->|Outbound request| Guard["Model Guard"]
    Guard -->|Checked request| Wiro["Wiro · Qwen 4 35B-A3B"]
    Wiro -->|Model response| Guard
    Guard -->|Checked response| Agent

    Agent -->|Findings and supporting evidence| API
    API -->|JSON Response| Operator
```

## How it works

AIOps supports two ways to investigate Kubernetes workloads:

- **Direct diagnostics:** The API retrieves Pod status, container logs, events, and CPU/memory metrics when available. This path does not make any LLM calls.
- **AI-assisted investigation:** The LangGraph agent investigates a user's question by calling the same diagnostic tools. Collected evidence is validated and sanitized before being passed to the agent. The model guard checks outbound requests and incoming responses from Wiro. The API returns the agent's findings, supporting evidence, and suggested next steps.

## Security

Security is enforced at both the application and Kubernetes levels.

- **Authentication:** JWT-based authentication with admin and operator roles.
- **Application-level authorization:** Each user has an allowed namespace list. The agent's tools enforce these restrictions using the caller's authorization context.
- **Kubernetes RBAC:** The agent uses a restricted ServiceAccount with read-only permissions for the required Kubernetes resources.
- **Evidence sanitization:** Shared validation checks evidence schemas, removes unexpected fields, verifies resource targets, and redacts sensitive text.
- **Model guardrails:** Outbound and inbound model interactions are checked before being used by the investigation agent.
- **Investigation logging:** Records investigation metadata without storing raw evidence.

AIOps does not give the LLM direct access to Kubernetes. All infrastructure access goes through authorized diagnostic tools.

## Run locally

You'll need Python 3.12, uv, and a Kubernetes cluster. If you need a local cluster, start with the [Kind guide](infra/kind/README.md).

1. Follow the [local setup guide](docs/local-development.md#configure-once) to install dependencies and configure the Wiro API key, JWT signing key, and restricted Kubernetes credentials.

2. Set up the account database and start the API from the repository root.

   ```bash
   uv run --locked alembic upgrade head
   uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8005 --no-access-log
   ```

3. [Create the first admin](docs/authentication.md#first-admin) if the database is empty, then sign in at [http://127.0.0.1:8005/](http://127.0.0.1:8005/). FastAPI serves the workspace directly. No frontend build is required. The [interactive API docs](http://127.0.0.1:8005/docs) remain available.

   Try a question like:

   `Why is Pod checkout-abc restarting in the aiops namespace?`

## Using the workspace

- **Investigate** runs one independent question in the selected namespace. Press Send or Enter to submit a question to the configured model. Use Shift+Enter for a new line. Expand the answer details to see tool calls and timing when available.
- **Pods** lists up to 100 Pods in the selected namespace. Search filters the loaded list. Open a Pod to inspect its containers, logs, events, and metrics. **Investigate with AI** fills in a question for you to review. Only submitting the question uses Wiro.
- **Users** lets admins create accounts, grant namespace access, change roles, and disable accounts.

The browser keeps the access token, drafts, and answers in memory. Reloading the page, signing out, or reaching session expiry clears them.

## Deploy or try the lab

- Use the [AIOps Helm guide](deploy/aiops/helm/aiops/README.md) to deploy the API inside Kubernetes.
- Deploy [SentinelShop](deploy/test-lab/README.md) to get sample workloads and controlled failures to investigate. It runs as a separate Helm release.
- Use the [incident benchmark](benchmark/README.md) to evaluate how AIOps diagnoses controlled failures.

## Offline checks

The test suite can run from a checkout without a local `.env`. It uses its own test configuration.

[CI](.github/workflows/ci.yml) also runs linting and renders both Helm charts.

```bash
uv sync --locked
RUN_K8S_INTEGRATION=0 uv run --locked python -m unittest discover -s tests -v
```
