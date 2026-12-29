# Set up the project

You do not need everything at once. Each row also needs the rows above it:

| You want to | You need |
| --- | --- |
| Run the automatic tests | Python and [uv](https://docs.astral.sh/uv/), see [Automatic checks](checks.md) |
| Explain and fix one build by hand, without a pull request | Docker Desktop, the [sandbox](sandbox.md), a read-only GitHub token and a Groq key, see [Agent](agent.md) |
| Let the agent open pull requests by itself | Node, a smee.io channel and the [GitHub App](#github-app-and-messages) |
| See the costs and the live state on one page | The [monitoring](monitoring.md) |

## Settings and secrets

`.env.example` lists the names of all settings:

| Setting | Needed? | What it is |
| --- | --- | --- |
| `ALLOWED_REPOSITORIES` | Yes | Repositories the tools may read, as `owner/name`, separated by commas |
| `GITHUB_TOKEN` | Yes | Read-only token with the repository permissions Actions and Contents. `get_run_logs` does not work without it, not even for a public repository |
| `GITHUB_APP_ID` | For pull requests | Number of the GitHub App, from its settings page |
| `GITHUB_APP_PRIVATE_KEY_PATH` | For pull requests | Where the private key file of the App is. Write the path with `/`, and keep the file outside this folder |
| `AUDIT_LOG_PATH` | No | Where the audit log goes. Empty means `logs/audit.jsonl` |
| `GROQ_API_KEY` | For the agent | Key for the AI model on Groq |
| `AWS_REGION` | Only for Bedrock | AWS region of the model |
| `GITHUB_WEBHOOK_SECRET` | For the backend | Random text of at least 32 characters. GitHub signs its messages with it |
| `DATABASE_PASSWORD` | For the backend | Password of the database. It is set at the first start of the database |
| `MONITORING_PASSWORD` | For the monitoring | Password of Grafana, for its database user and for `admin`. Letters and numbers only |
| `METRICS_URL` | No | Where the live numbers go. Empty means the Prometheus that `compose.yaml` starts |
| `DATABASE_URL` | No | Address of the database. Empty means the one that `compose.yaml` starts |

Copy `.env.example` to `.env` and put the real values in `.env`. Git ignores `.env`, so it stays on your computer. Never put a real key in `.env.example`, in code or in a screenshot.

## GitHub App and messages

This is needed once, for a repository that the agent may fix:

1. **Protect the main branch** with a rule that asks for a pull request and one approval. Do this first, see [Pull requests](pull-requests.md).
2. **Open a channel** on [smee.io](https://smee.io/new). It passes GitHub's messages on to this computer. It is free, and only for development.
3. **Create a GitHub App.** The webhook address is the smee address, and the secret is `GITHUB_WEBHOOK_SECRET`. Permissions: Actions read-only, Contents and Pull requests read and write. Event: Workflow run.
4. **Create a private key** for the App, keep the file outside this folder, and install the App only on the repositories in `ALLOWED_REPOSITORIES`.

Then run this in a terminal of its own, next to the backend and the worker:

```
npx smee-client@3.1.1 --url YOUR_SMEE_ADDRESS --target http://127.0.0.1:8000/webhook
```

Version 3.1.1 works with Node 18 and newer. Newer versions need Node 20.18 or newer. Everybody who knows the smee address can read the messages, so keep it private.

## Start everything

Open Docker Desktop first. Then start the database:

```
docker compose up -d --wait database
```

These three run at the same time, so each one needs a terminal of its own in the project folder:

| Terminal | What runs there | Command |
| --- | --- | --- |
| 1 | [Backend](backend.md) | `python -m uv run --env-file .env python -m build_fixer.backend` |
| 2 | smee, which passes GitHub's messages on | The `npx` command [above](#github-app-and-messages) |
| 3 | [Worker](backend.md#worker) | `python -m uv run --env-file .env python -m build_fixer.backend.worker` |

When a build of an allowed repository fails now, the worker starts the agent. To stop, press Ctrl+C in each terminal, and then run `docker compose stop`. The saved jobs stay.
