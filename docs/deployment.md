# Docker image, Kubernetes and AWS

## Docker image

The backend also exists as a Docker image, for Kubernetes. You do not need it to run the project on a PC. The worker has no image: it needs Docker for the [sandbox](sandbox.md), and a container that controls Docker can take over the whole computer.

| Guard | What it does |
| --- | --- |
| No secrets inside | `.dockerignore` lets only our code and its package list in. The settings come at the start |
| Normal user | The program does not run as root, and it needs no right to write to the disk |
| Exact versions | Python has a fixed fingerprint, and the packages come from `uv.lock` |
| Scan first | GitHub publishes only the image that was tested and scanned. A serious hole that a newer version closes stops it |

GitHub Actions builds it in `.github/workflows/image.yml` and publishes it as `ghcr.io/rajeev883/ai-build-fixer` after each change to the main branch.

## Kubernetes

Kubernetes keeps programs running: it starts them again when they stop, and it gives each one only the rights and the ways that its files name. [kind](https://kind.sigs.k8s.io) runs a small Kubernetes inside Docker on this computer. The backend and a database of its own run there. The worker stays outside, see [Docker image](#docker-image).

You do not need this to use the project on a PC. It needs about 1 GB of memory, so stop the other parts first: `docker compose stop`.

| Guard | What it does | File |
| --- | --- | --- |
| Few rights | Kubernetes refuses a container that runs as root or wants special rights | `namespace.yaml` |
| Closed network | Only the backend reaches the database. The database reaches nobody | `network.yaml` |
| Local only | Only programs on this computer reach the backend | `cluster.yaml` |
| Few secrets | Kubernetes gets four settings, and not the keys for the AI model and the GitHub App | `scripts/kubernetes_secret.py` |
| Limits | Each container gets at most 256 MB of memory | `backend.yaml`, `database.yaml` |

Docker Desktop brings `kubectl` along. Install kind once with `winget install Kubernetes.kind`, and open a new terminal. VS Code may turn on the `.venv` of the project there after a moment, and this can interrupt a command. So wait until the prompt shows `(ai-build-fixer)`, and run `deactivate`. Then start the cluster, the programs and the settings, one command after the other:

```
kind create cluster --config infra/kubernetes/cluster.yaml
```

```
kubectl apply -k infra/kubernetes
```

```
python -m uv run --env-file .env python scripts/kubernetes_secret.py | kubectl apply -f -
```

```
kubectl -n build-fixer get pods --watch
```

After one or two minutes, both show `1/1` and `Running`. The backend may start again once or twice, until the database is ready. Press Ctrl+C, then open http://127.0.0.1:8001/health. It shows `{"status":"ok"}`.

If `kind create cluster` stops without a result, run the delete command at the end of this chapter and try again.

This worked on a Windows PC with 8 GB of memory on 2026-12-30: both programs started, and Kubernetes replaced a deleted backend by itself. The six tests of the check "Kubernetes" passed there too, among them the stranger in the network and the new database pod. To run them on a new cluster: `python -m uv run --env-file .env pytest -m kubernetes`. They add two made-up jobs to the database of the cluster. The worker has not done a whole job with this database on the PC, but it did on the [AWS server](#aws-demo).

To use it with the worker, let smee send to `http://127.0.0.1:8001/webhook`, and open a way to the database in a terminal of its own:

```
kubectl -n build-fixer port-forward service/database 5433:5432
```

Then set `DATABASE_URL=postgresql://build_fixer@127.0.0.1:5433/build_fixer` in `.env` and start the [worker](backend.md#worker).

This deletes the cluster **and the jobs in its database**. The database of `compose.yaml` stays:

```
kind delete cluster --name build-fixer
```

## AWS demo

`infra/aws/` describes one small server for a short demo, with Terraform. It runs the same Kubernetes files as this computer, and the worker next to it. [The steps are here](../infra/README.md#aws-demo).

| Guard | What it does |
| --- | --- |
| No open door | Nothing can connect to the server. It connects to GitHub, smee.io and AWS by itself |
| Ends by itself | After 4 hours, the server switches off, and AWS deletes it together with its disk |
| Small only | Terraform refuses every server that is not on a short list of small ones |
| No secrets in Terraform | Terraform writes everything it knows into a file. So our secrets go another way, through the Parameter Store of AWS |
| Closed for containers | A container on the server, such as the sandbox, cannot get the server's rights on AWS |

**Result on 2027-01-02** ([video](https://www.youtube.com/watch?v=NJSlPycyvhw)): Terraform created the server in Mumbai, and `demo.sh` started the cluster, the backend, the database and the worker without a repair. Then we broke the free shipping rule of the sample app on purpose, and [the build failed](https://github.com/rajeev883/build-fixer-sample-app/actions/runs/53205313683). The agent found the cause and opened [this pull request](https://github.com/rajeev883/build-fixer-sample-app/pull/10) about one minute after the failed build. In the sandbox, 2 tests failed and 59 passed without the fix, and all 61 passed with it. The job used 4 calls to the AI model, $0.0045 at the normal price. Afterwards, Terraform deleted the server, its network and its rights, and AWS showed the server as `terminated`.

This was one run with one easy mistake. We did not try what happens after 4 hours, when the server should delete itself.
