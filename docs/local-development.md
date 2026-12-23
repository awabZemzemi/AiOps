# Local Ubuntu development

This is the startup guide for FastAPI outside Kubernetes. For a containerized
cluster deployment, use the [AIOps Helm guide](../deploy/aiops/helm/aiops/README.md)
instead. Work from the repository root with Python 3.12 and uv 0.13.8.

## Configure once

```bash
uv sync --locked
test -f .env || cp .env.example .env
chmod 600 .env
```

Set `WIRO_API_KEY` privately in `.env` for Qwen 4 35B-A3B via the
[Wiro Direct LLM Gateway](https://wiro.ai/docs/completions-api/). Use a project
key with generation access. For Signature projects, set `WIRO_API_SECRET` separately or use `KEY:SECRET` as the key value.

Generate a JWT signing key only when one
is not already configured (replacing it would invalidate existing tokens):

```bash
uv run --locked python - <<'PY'
from dotenv import dotenv_values, set_key
import secrets
if not dotenv_values('.env').get('AIOPS_JWT_SECRET'):
    set_key('.env', 'AIOPS_JWT_SECRET', secrets.token_urlsafe(48))
PY
```

Provision and renew restricted Kubernetes credentials using the
[local credential guide](../deploy/aiops/README.md#generate-and-renew-private-local-credentials).
Set `AIOPS_KUBERNETES_MODE=kubeconfig` and `AIOPS_KUBECONFIG_PATH` to that private
file in `.env`. Never point to a developer's privileged kubeconfig. The backend
loads the root `.env`; exported variables take precedence. Neither secret values
nor the private kubeconfig belong in Git.

## Start FastAPI

```bash
uv run --locked alembic upgrade head
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8005 --no-access-log
```

Startup requires valid authentication settings, a migrated database and model
configuration. The graph is built once. `/health` performs no cluster/model call;
Kubernetes credentials are checked when collection is requested. Missing/invalid
credential configuration fails closed, and expired tokens require renewal.

Open the [workspace](http://127.0.0.1:8005/) and sign in with an application account.
Follow the [account bootstrap guide](authentication.md#first-admin) if the database is empty.
The [API docs](http://127.0.0.1:8005/docs) and [health check](http://127.0.0.1:8005/health) are also available.
Use either local Uvicorn or a Kubernetes port-forward on port 8005, not both.

## Use a non-expiring development token

For local FastAPI on `127.0.0.1`, you can configure one reusable bearer token.
Use an existing development account with the role and namespaces you need.
Before adding the token settings, log in as that account and copy its `id` from the
[`GET /auth/me` response](authentication.md#api-examples).

Generate a token and print its SHA-256 hash from the repository root.

```bash
DEV_TOKEN=$(uv run --locked python -c 'from secrets import token_urlsafe; print("aiops_dev_" + token_urlsafe(32))')
printf '%s' "$DEV_TOKEN" | uv run --locked python -c 'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'
```

Set `AIOPS_DEV_TOKEN_SHA256` to the printed hash and `AIOPS_DEV_TOKEN_USER_ID`
to the account UUID in your local `.env`. FastAPI requires both settings when
either is present. Restart FastAPI and verify the token from the same shell,
using the port you passed to Uvicorn.

```bash
printf 'Authorization: Bearer %s\n' "$DEV_TOKEN" |
  curl -fsS --header @- http://127.0.0.1:8000/auth/me
```

If you need the raw token for an API client, run `printf '%s\n' "$DEV_TOKEN"`
in a private terminal and save the value in the client's secret storage. Run
`unset DEV_TOKEN` when finished. Keep the raw token out of `.env`, Git, and logs.

To revoke it, remove both settings from `.env` and the process environment, then
restart FastAPI. To rotate it, generate a new token, replace the hash, and
restart. Disabling the account blocks the token on its next request. Kubernetes
in-cluster mode rejects development token configuration at startup.

## Collect evidence without the model

The CLI requires exported Kubernetes settings; it does not load `.env` itself:

```bash
export AIOPS_KUBERNETES_MODE=kubeconfig
export AIOPS_KUBECONFIG_PATH="$HOME/.config/aiops/agent.kubeconfig"
uv run --locked python -m diagnostic_service crash-demo -n aiops --tail-lines 20
```

Choose an existing Pod; the Helm-managed lab Pod is normally named
`sentinelshop-lab-crash-demo`. See the [collector reference](../diagnostic_service/README.md)
for Python imports, evidence fields and bounds. Real investigations send sanitized
prompts and bounded, minimized evidence to the configured external model. The
direct evidence API and CLI use a richer sanitized report. Target names and useful
network diagnostics can be retained. Treat diagnostic output as sensitive because
pattern-based redaction covers recognized formats and configured literals.

## Logs and dependencies

The private `operations.jsonl` log defaults to `logs/backend/`. Configure
`AIOPS_LOG_DIR` for another location. It rotates at 5 MiB with three backups and
records only investigation metadata. The HTTP investigation path disables payload
tracing. Historical transcripts and the separate benchmark artifacts require their
own retention and handling decisions.

`pyproject.toml` and `uv.lock` are the root environment's source of truth. Use
`uv sync --locked` and `uv pip check`; update the lock through uv rather than
freezing an environment. SentinelShop has separate per-service container
requirements and is not a uv workspace member. Offline checks are listed in the
[root README](../README.md#offline-checks).
