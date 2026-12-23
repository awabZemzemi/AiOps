"""Run a campaign with temporary local accounts, leaving the user's API and DB alone."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from dotenv import dotenv_values

from benchmark.cli import main, parser
from benchmark.catalog import load_catalog
from benchmark.runner import OPERATOR, plan
from benchmark.manifests import NS
from benchmark.safety import CONTEXT, SafetyError, cluster_identity, namespace_state
from scripts.create_agent_kubeconfig import create


def local():
    argv = ["run", *sys.argv[1:]]
    args = parser().parse_args(argv)
    if args.dry_run:
        return main(argv)
    plan(load_catalog(), args.suite or args.incident_id, args.start_at)
    cluster_identity()
    if not namespace_state():
        raise SafetyError("Run benchmark.cli prepare and apply the local read-only grant first")
    from backend.auth.database import make_engine, make_sessions
    from backend.auth.models import User
    from backend.auth.security import hash_password

    os.umask(0o077)
    settings = {**dotenv_values(".env"), **os.environ}
    if not settings.get("WIRO_API_KEY"):
        raise SafetyError("Set WIRO_API_KEY before starting a local run")
    with TemporaryDirectory(prefix="aiops-bench-") as tmp, socket.socket() as sock:
        # Bind once. Only send generated credentials to this server.
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        db = f"sqlite:///{tmp}/accounts.db"
        create(CONTEXT, tmp + "/agent")
        env = dict(os.environ, AIOPS_DATABASE_URL=db, AIOPS_LOG_DIR=tmp + "/logs",
                   AIOPS_JWT_SECRET=secrets.token_urlsafe(48), AIOPS_KUBERNETES_MODE="kubeconfig",
                   AIOPS_KUBECONFIG_PATH=tmp + "/agent", LANGSMITH_TRACING="false",
                   LANGCHAIN_TRACING_V2="false", PYTHON_DOTENV_DISABLED="1")
        for key in ("AIOPS_DEV_TOKEN_USER_ID", "AIOPS_DEV_TOKEN_SHA256", "AIOPS_BENCH_ADMIN_TOKEN"):
            env.pop(key, None)
        for key in ("WIRO_API_KEY", "WIRO_API_SECRET", "AIOPS_LOG_REDACT_VALUES"):
            env[key] = settings.get(key) or ""
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
        admin = secrets.token_urlsafe(32)
        engine = make_engine(db)
        with make_sessions(engine).begin() as session:
            session.add(User(username="temporary_admin", password_hash=hash_password(admin),
                             role="admin", allowed_namespaces=[]))
        engine.dispose()
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app",
                                    "--fd", str(sock.fileno()), "--no-access-log"],
                                   env=env, pass_fds=(sock.fileno(),))
        try:
            with httpx.Client(base_url=url, trust_env=False) as api:
                for _ in range(100):
                    if process.poll() is not None:
                        raise SafetyError("Local API exited during startup")
                    try:
                        api.get("/health").raise_for_status()
                        break
                    except httpx.ConnectError:
                        time.sleep(.2)
                else:
                    raise SafetyError("Local API did not start")
                auth = api.post("/auth/token", data={"username": "temporary_admin", "password": admin})
                token = auth.raise_for_status().json()["access_token"]
                password = secrets.token_urlsafe(32)
                api.post("/users", headers={"Authorization": f"Bearer {token}"}, json={
                    "username": OPERATOR, "password": password, "role": "operator",
                    "allowed_namespaces": [NS]}).raise_for_status()
            os.environ.update(AIOPS_BENCH_URL=url, AIOPS_BENCH_PASSWORD=password)
            return main(argv)
        finally:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    try:
        if not Path("alembic.ini").is_file():
            raise SafetyError("Run this command from the repository root")
        sys.exit(local())
    except (SafetyError, httpx.HTTPError, subprocess.SubprocessError, OSError) as error:
        sys.exit(f"Local benchmark stopped: {error}")
