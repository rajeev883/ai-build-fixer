"""The real cluster of infra/kubernetes. Run it with: pytest -m kubernetes

It is made for the check on GitHub: it adds a job and starts the database again.
"""

import hashlib
import hmac
import os
import subprocess
import time
from pathlib import Path

import httpx2
import pytest
from helpers import REPOSITORY, failed_run, to_body

from build_fixer.backend.jobs import JobQueue

pytestmark = pytest.mark.kubernetes

# The way through cluster.yaml, network.yaml and backend.yaml into the container
BACKEND = "http://127.0.0.1:8001"
CLUSTER = "kind-build-fixer"
IMAGE = "ghcr.io/rajeev883/ai-build-fixer:main"
MANIFESTS = Path(__file__).parents[2] / "infra/kubernetes"

# Prints "open" if it can reach the database, and "closed" if nobody answers.
KNOCK = """
import socket
try:
    socket.create_connection(("database.build-fixer.svc.cluster.local", 5432), timeout=4).close()
    print("open")
except TimeoutError:
    print("closed")
"""


def kubectl(*arguments: str, check: bool = True) -> str:
    done = subprocess.run(  # noqa: S603
        # Named, so a test never touches another cluster of this computer.
        ["kubectl", f"--context={CLUSTER}", "--namespace=build-fixer", *arguments],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0 or not check, done.stderr
    return done.stdout.strip() if check else done.stdout + done.stderr


def send(body: bytes) -> int:
    secret = os.environ["GITHUB_WEBHOOK_SECRET"].encode()
    signature = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": "workflow_run", "X-Hub-Signature-256": signature}
    return httpx2.post(f"{BACKEND}/webhook", content=body, headers=headers).status_code


def jobs_of(run_id: int) -> str:
    question = f"SELECT repository, status FROM jobs WHERE run_id = {run_id}"  # noqa: S608
    return kubectl("exec", "database-0", "--", "psql", "-U", "build_fixer", "-At", "-c", question)


def test_a_job_survives_a_new_database_pod() -> None:
    run_id = time.time_ns()
    assert send(to_body(failed_run(id=run_id))) == 202

    kubectl("delete", "pod", "database-0", "--wait")
    kubectl("rollout", "status", "statefulset/database", "--timeout=60s")

    assert jobs_of(run_id) == f"{REPOSITORY}|waiting"
    # The backend finds the new database by itself.
    assert send(to_body(failed_run(id=run_id + 1))) == 202


def test_the_backend_reaches_the_database() -> None:
    assert kubectl("exec", "deployment/backend", "--", "python", "-c", KNOCK) == "open"


def test_the_worker_reaches_the_queue_from_outside() -> None:
    forward = subprocess.Popen(  # noqa: S603
        ["kubectl", f"--context={CLUSTER}", "--namespace=build-fixer", "port-forward"]  # noqa: S607
        + ["service/database", "5433:5432"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert forward.stdout is not None
        # It writes this line as soon as the way is open.
        assert "127.0.0.1:5433" in forward.stdout.readline()
        url = "postgresql://build_fixer@127.0.0.1:5433/build_fixer"
        assert set(JobQueue(url, os.environ["DATABASE_PASSWORD"]).count()) >= {"waiting"}
    finally:
        forward.terminate()
        forward.wait()


def test_a_stranger_does_not_reach_the_database() -> None:
    name = f"stranger-{time.time_ns()}"
    # In another part of the cluster, where our network rules do not count for the stranger.
    place = "--namespace=default"
    try:
        kubectl(
            "run",
            name,
            place,
            f"--image={IMAGE}",
            "--image-pull-policy=IfNotPresent",
            "--restart=Never",
            "--command",
            "--",
            "python",
            "-c",
            KNOCK,
        )
        kubectl("wait", place, f"pod/{name}", "--for=jsonpath={.status.phase}=Succeeded")
        assert kubectl("logs", place, name) == "closed"
    finally:
        kubectl("delete", "pod", place, name, "--ignore-not-found")


def test_kubernetes_refuses_a_container_with_too_many_rights() -> None:
    answer = kubectl(
        "run", "too-strong", f"--image={IMAGE}", "--privileged", "--dry-run=server", check=False
    )

    assert "violates PodSecurity" in answer


def test_the_cluster_runs_what_the_files_say() -> None:
    """Also finds a field that Kubernetes silently changed or that somebody changed by hand."""
    done = subprocess.run(  # noqa: S603
        ["kubectl", f"--context={CLUSTER}", "diff", "-k", str(MANIFESTS)],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
