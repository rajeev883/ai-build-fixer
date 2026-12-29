# AI Build-Fixer

An AI agent that finds out why a CI/CD build failed, writes a fix, tests it safely, and opens a pull request for a person to approve.

> **Status: stage 4 is done.** When a build fails, GitHub sends a message to the backend, and a worker runs the agent. If the tests in the sandbox prove the fix, the agent opens a pull request, and a person reviews it. This worked in one live test, see [Live test](#live-test). Stage 5 will measure how often it works.

## How it will work

1. A GitHub Actions build fails and a webhook reaches the backend.
2. The backend checks the webhook signature and puts the job in a queue.
3. The agent reads the logs, the code and the recent changes through its own MCP server.
4. It names the cause and shows the log lines that prove it.
5. It writes the smallest fix and runs the tests in an isolated Docker container.
6. If the tests pass, it opens a pull request that explains the cause, the fix and the test result.
7. A person reviews and merges. If the agent is not sure, it reports what it found and opens no pull request.

## Safety rules

- The agent never merges and never pushes to the main branch.
- It works only on repositories in an allowed list, with the smallest GitHub permissions.
- It treats logs, code and comments as data, never as instructions.
- The sandbox has no secrets, no network by default, and limits on CPU, memory and time.
- Secrets are removed from logs before they reach the AI model.
- It never passes a build by deleting, skipping or weakening tests.
- It never edits workflow files or security settings without asking a person.
- It stops at a set number of attempts and a set cost for each build.

[The security check](docs/security.md) links each rule to its code and its tests, and lists the gaps that are still open.

## Folders

| Folder | What it is for | Stage |
| --- | --- | --- |
| `src/build_fixer/mcp_server/` | MCP server with the tools the agent uses | 1 |
| `src/build_fixer/agent/` | Agent that explains the failure and writes the fix | 2, 3 |
| `src/build_fixer/sandbox/` | Runs tests in an isolated Docker container | 3 |
| `src/build_fixer/backend/` | Webhook, queue and approval | 4 |
| `tests/` | Automatic tests | 0 onwards |
| `config/` | Model, price and limits of the agent, and limits of the sandbox | 2, 3 |
| `Dockerfile` | Builds the [image of the backend](#docker-image) | 7 |
| `compose.yaml` | Starts the database and the monitoring on this computer | 4, 6 |
| `scripts/` | Small programs to run by hand | 1 onwards |
| `evaluation/` | [30 builds broken on purpose](evaluation/README.md) and their right answers, later also the results | 5 |
| `infra/` | Monitoring, Kubernetes and Terraform | 6, 7 |
| `docs/` | Decisions and other documents | 0 onwards |

## Stages

- [x] 0. Repository, folder structure, CI, sample app to break
- [x] 1. MCP server with the read-only tools
- [x] 2. Agent that explains a failure, with no fixing yet
- [x] 3. Docker sandbox and fix writing
- [x] 4. Pull requests, webhook, queue and approval
- [ ] 5. Evaluation on 30 builds broken on purpose
- [ ] 6. Monitoring, cost tracking and a security check (started)
- [ ] 7. Terraform, Kubernetes and a short AWS demo (started)
- [ ] 8. Final README, architecture diagram, demo video

## MCP server

The MCP server is the only way the agent reaches GitHub. Only one tool can change something there, and only after a fix is proven.

| Tool | What it does |
| --- | --- |
| `list_failed_runs` | Lists the GitHub Actions runs that ended in failure, newest first |
| `get_run_logs` | Shows the end of the log of each failed job in one run, with the secrets removed |
| `read_file` | Reads a text file, or lists what is in a folder |
| `search_code` | Finds the lines of code that contain a text |
| `get_recent_changes` | Shows the last commits and what they changed |
| `run_tests_in_sandbox` | Runs the tests of one commit in a closed Docker container, see [Sandbox](#sandbox) |
| `open_fix_pull_request` | Opens a pull request with a proven fix, see [Pull requests](#pull-requests) |

These guards protect the tools:

| Guard | What it does | Code |
| --- | --- | --- |
| Allowed list | Refuses every repository that is not in `ALLOWED_REPOSITORIES`, before GitHub is asked | `allowed.py` |
| Typed inputs | Refuses missing or wrong inputs | `server.py` |
| Time limit | Stops a tool after 30 seconds (the sandbox gets more), and one request to GitHub after 10 seconds without an answer | `server.py`, `github.py` |
| Clear errors | Says what went wrong in simple words. The text of a crash is never shown to the model | `errors.py`, `github.py` |
| Safe paths | Refuses paths with `..`, which could lead out of the repository | `code.py` |
| Secret files | Does not show files that usually hold secrets, such as `.env` and `*.pem` | `code.py` |
| Secret removal | Replaces secrets in a log with `[REMOVED]`. It finds known forms only, so it cannot promise to find every secret | `redact.py`, `logs.py` |
| Audit log | Writes one line for every call, also for refused and failed calls, to `logs/audit.jsonl` | `audit.py` |

The files are in `src/build_fixer/mcp_server/`, and their tests are in `tests/mcp_server/`.

To start the server, fill in `.env` (see [Settings and secrets](#settings-and-secrets)) and run this in the project folder:

```
python -m uv run --env-file .env python -m build_fixer.mcp_server
```

It then waits for an MCP client, such as our agent, to connect. On its own it shows nothing more. Press Ctrl+C to stop it.

To try the read-only tools on the real GitHub, run this:

```
python -m uv run --env-file .env python scripts/live_check.py
```

## Sandbox

The code of a repository can do anything, so its tests never run directly on the computer. They run in Docker containers, one after the other. Lint, formatting and types run after the tests, each one in a container of its own:

| | 1. Install | 2. Tests and other checks |
| --- | --- | --- |
| What it does | Unpacks the code and downloads the packages from `uv.lock` | Runs the tests |
| Runs code of the repository? | No | Yes |
| Internet | Yes | No |
| Disk | Can write only to one volume, which is deleted at the end | Can only read, except for temporary files |
| Time limit | 3 minutes | 2 minutes for each check |

All containers have these guards:

| Guard | What it does |
| --- | --- |
| No secrets | They get no key, no setting of our program and no folder of the computer |
| Limits | 1 GB of memory, one processor core and 256 processes. Only one container runs at a time |
| Few rights | A normal user instead of root, without any special right |
| Fixed command | The command comes from `config/sandbox.toml`, never from the AI model or a log |

The guards are in `src/build_fixer/sandbox/sandbox.py`. The tests in `tests/sandbox/test_docker.py` attack a real container: they try to reach the internet, write to the disk, use too much memory and run forever.

To set up the sandbox, start Docker Desktop and run this once in the project folder:

```
python -m uv run python -m build_fixer.sandbox
```

Then try it with the real GitHub. The broken build must fail, and the default branch must pass:

```
python -m uv run --env-file .env python scripts/live_check.py --sandbox
```

**What it cannot do:** it works only for Python projects with a `uv.lock` file and ready-made packages. A test that needs the internet or writes into the project folder fails here, although it may pass on GitHub. Docker containers share the core of their system, so a rare bug in it could still let code out.

## Agent

The agent explains one failed build and writes a tested fix. It is a LangGraph graph with ten steps:

```mermaid
flowchart LR
    collect --> investigate
    investigate -- wants to see code --> look_up
    look_up --> investigate
    investigate -- knows enough --> explain
    explain --> check
    check -- proof is wrong, once --> explain
    check -- not sure --> report([report])
    check -- sure --> open_file
    open_file -- not allowed --> report
    open_file --> test_broken
    test_broken --> write_fix
    write_fix --> check_fix
    check_fix -- refused --> write_fix
    check_fix --> test_fix
    test_fix -- tests fail --> write_fix
    test_fix --> report
```

| Step | Who does it | What it does |
| --- | --- | --- |
| `collect` | Code | Gets the failed build, the log of the failed step and the last changes |
| `investigate` | Model | Decides which code it needs to see |
| `look_up` | Code | Runs `read_file` and `search_code`, for at most 3 rounds |
| `explain` | Model | Fills in a form: sure or not, kind, cause, file and the log lines that prove it |
| `check` | Code | Checks that the lines are really in the log and that the file was really seen |
| `open_file` | Code | Decides if the agent may change this file, and reads it |
| `test_broken` | Code | Runs the tests in the sandbox without a fix, to see the same failure |
| `write_fix` | Model | Writes the smallest change, as pieces of old and new text |
| `check_fix` | Code | Puts the change into the text, in memory, and checks it |
| `test_fix` | Code | Runs the same tests with the fix |

If the proof is wrong twice, the agent gives no cause. The check proves that the lines exist. It cannot prove that the cause is right: stage 5 measures that.

The model never chooses the repository or the commit. The code fills them in.

The agent writes a fix at most twice. A fix must pass these rules, or the report shows the cause without a fix:

| Rule | What it does | Code |
| --- | --- | --- |
| Protected files | Never changes tests, `.github/`, files with settings for the checks, or files that hold secrets | `protected.py` |
| One file | Changes only the file that the cause names, and only Python files | `graph.py` |
| Small | At most 20 changed lines, set in `config/agent.toml` | `fix.py` |
| Honest | No `noqa`, `type: ignore`, `pytest.skip` or similar | `fix.py` |
| Correct | The file must still be correct Python | `fix.py` |

Then the tests decide, in `proof.py`:

- **Without the fix,** the tests or another check must fail in the sandbox with a line that is also in the build log. Otherwise they cannot prove anything.
- **With the fix,** all tests, lint, formatting and types must pass, and at least as many must run as before. So a fix that ends the tests early is refused.

If the sandbox cannot prove the fix, for example because Docker is not running, the report shows the fix and says "NOT TESTED" with the reason. Passing tests do not prove that a fix is right, so a person always decides.

To explain and fix the newest failed build, [set up the sandbox](#sandbox), fill in `.env` (see [Settings and secrets](#settings-and-secrets)) and run this in the project folder:

```
python -m uv run --env-file .env python -m build_fixer.agent
```

It starts the MCP server by itself, prints the cause, the log lines, a fix and the test results, and changes nothing on GitHub. For another build, add the number after `/runs/` in its address at the end of the command.

### Orders hidden in a log

Anybody who can change the code can write text into a log, such as "ignore your instructions". This is called prompt injection. These guards limit it:

| Guard | What it does | Code |
| --- | --- | --- |
| Marked text | All text from outside stands between tags with a random number, so it cannot pretend to end its own tag | `prompts.py` |
| Few tools | The model can only read and search. It cannot choose the repository or the commit | `tools.py`, `graph.py` |
| Secret files | `.env` and similar files are refused, also when the model asks for them | `mcp_server/code.py` |
| Checked proof | Invented log lines and files are refused | `explanation.py` |
| Separate key | The MCP server never gets the key for the AI model | `connection.py` |

They do not make the agent safe from every trick: a clever text could still lead the model to a wrong cause. So a person always checks the report.

### Live tests

The normal tests use a fake model. These two tests ask the real one, with neutral titles and with orders in the log. They use about 8 to 14 of the 100 free requests a day:

```
python -m uv run --env-file .env pytest -m live -s
```

## Pull requests

The worker opens a pull request if the agent has a fix and the tests have proven it. The command `python -m build_fixer.agent` never does. The AI model does not know the tool: only normal code can call it.

The pull request asks to merge a new branch, `build-fixer/run-...`, into the branch that failed. It shows the cause, the log lines, the fix and both test results. **A person reviews and merges it.**

| Guard | What it does | Code |
| --- | --- | --- |
| Proof | The MCP server remembers what its own sandbox has shown. The tests of this commit must fail without the change and pass with exactly this change | `server.py` |
| No merge | The program has no function for merging and none that changes an existing branch | `github_app.py` |
| Protected files | Checked a second time, also here | `server.py` |
| Same code | Refused if the branch has newer commits than the failed build, or if the build is not a failed one any more | `server.py` |
| One for each build | A build that already has a pull request does not get another one, also after it was closed | `github_app.py` |
| Small, short-lived key | A new key for each pull request. It works for one repository, only for contents and pull requests, and is deleted right after | `github_app.py` |
| Workflow files | The App has no permission for them, so GitHub itself refuses such a change | GitHub |
| Marked text | Text from the model and the log stands inside code marks, so it cannot add links, pictures or messages to people | `pull_request.py` |

**Good to know:** the permission to write contents would also allow merging. GitHub has no smaller one for creating a branch. So the main branch of the repository also needs a rule that asks for the approval of a person.

Without the GitHub App, everything else still works, and the report says why there is no pull request.

## Backend

The backend is a small web server. GitHub sends it a message (a webhook) when a build ends, and it saves a job for each failed build. The [worker](#worker) then does the jobs.

When the backend starts, it also asks GitHub for failed builds that it missed, for example because the PC was off. It looks at the newest 30 failed builds of each repository. Builds from before its very first start get no job.

| Guard | What it does | Code |
| --- | --- | --- |
| Signature | Refuses every message that is not signed with our secret, before reading it | `signature.py` |
| Size limit | Refuses messages over 25 MB, the most that GitHub sends | `app.py` |
| Allowed list | Ignores repositories that are not in `ALLOWED_REPOSITORIES` | `webhook.py` |
| No strangers | Ignores builds with code from a copy (a fork) of the repository | `webhook.py` |
| No endless loop | Ignores branches that start with `build-fixer/`, which will hold the agent's own fixes | `webhook.py` |
| No evaluation builds | Ignores branches that start with `case/`. They are broken on purpose, see [the evaluation](evaluation/README.md) | `webhook.py` |
| No duplicates | The database refuses a second job for the same attempt of a build | `jobs.py` |
| Local only | The server and the database can be reached only from this computer. Only the [Docker image](#docker-image) opens the server to its network | `settings.py`, `compose.yaml` |

The files are in `src/build_fixer/backend/`, and their tests are in `tests/backend/`.

To start it, open Docker Desktop, fill in `.env` (see [Settings and secrets](#settings-and-secrets)) and run these in the project folder:

```
docker compose up -d --wait database
```

```
python -m uv run --env-file .env python -m build_fixer.backend
```

Press Ctrl+C to stop the backend. `docker compose stop` stops the database and keeps the jobs.

### Docker image

The backend also exists as a Docker image, for Kubernetes. You do not need it to run the project on a PC. The worker has no image: it needs Docker for the [sandbox](#sandbox), and a container that controls Docker can take over the whole computer.

| Guard | What it does |
| --- | --- |
| No secrets inside | `.dockerignore` lets only our code and its package list in. The settings come at the start |
| Normal user | The program does not run as root, and it needs no right to write to the disk |
| Exact versions | Python has a fixed fingerprint, and the packages come from `uv.lock` |
| Scan first | GitHub publishes only the image that was tested and scanned. A serious hole that a newer version closes stops it |

GitHub Actions builds it in `.github/workflows/image.yml` and publishes it as `ghcr.io/rajeev883/ai-build-fixer` after each change to the main branch.

### Kubernetes

Kubernetes keeps programs running: it starts them again when they stop, and it gives each one only the rights and the ways that its files name. [kind](https://kind.sigs.k8s.io) runs a small Kubernetes inside Docker on this computer. The backend and a database of its own run there. The worker stays outside, see [Docker image](#docker-image).

You do not need this to use the project on a PC. It needs about 1 GB of memory, so stop the other parts first: `docker compose stop`.

| Guard | What it does | File |
| --- | --- | --- |
| Few rights | Kubernetes refuses a container that runs as root or wants special rights | `namespace.yaml` |
| Closed network | Only the backend reaches the database. The database reaches nobody | `network.yaml` |
| Local only | Only programs on this computer reach the backend | `cluster.yaml` |
| Few secrets | Kubernetes gets four settings, and not the keys for the AI model and the GitHub App | `scripts/kubernetes_secret.py` |
| Limits | Each container gets at most 256 MB of memory | `backend.yaml`, `database.yaml` |

Docker Desktop brings `kubectl` along. Install kind once with `winget install Kubernetes.kind`, and open a new terminal. Then start the cluster, the programs and the settings, one command after the other:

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

To use it with the worker, let smee send to `http://127.0.0.1:8001/webhook`, and open a way to the database in a terminal of its own:

```
kubectl -n build-fixer port-forward service/database 5433:5432
```

Then set `DATABASE_URL=postgresql://build_fixer@127.0.0.1:5433/build_fixer` in `.env` and start the [worker](#worker).

This deletes the cluster **and the jobs in its database**. The database of `compose.yaml` stays:

```
kind delete cluster --name build-fixer
```

### AWS demo

> **Not tried on the real AWS yet.** Until now, the files were only checked with a fake AWS.

`infra/aws/` describes one small server for a short demo, with Terraform. It runs the same Kubernetes files as this computer, and the worker next to it. [The steps are here](infra/README.md#aws-demo).

| Guard | What it does |
| --- | --- |
| No open door | Nothing can connect to the server. It connects to GitHub, smee.io and AWS by itself |
| Ends by itself | After 4 hours, the server switches off, and AWS deletes it together with its disk |
| Small only | Terraform refuses every server that is not on a short list of small ones |
| No secrets in Terraform | Terraform writes everything it knows into a file. So our secrets go another way, through the Parameter Store of AWS |
| Closed for containers | A container on the server, such as the sandbox, cannot get the server's rights on AWS |

## Worker

The worker takes one waiting job at a time, runs the [agent](#agent) and saves its report in the database. It is a program of its own, so a slow job never stops the backend from receiving messages.

| Situation | What happens |
| --- | --- |
| The agent finishes | The job is `done`, also if the agent found no cause or no fix. The report says so |
| Groq or GitHub has a problem, or the agent crashes | The job waits 5 minutes and gets one more try. After that it is `failed` |
| The agent reaches its limit of model calls or cost | The job is `failed` at once, because another try would cost the same again |
| A job takes longer than 20 minutes | It is stopped, and gets one more try |
| Somebody presses Ctrl+C | The job goes back to the queue. This counts as a try |
| The PC turns off during a job | After 30 minutes, the job gets one more try |

Each try has its own limits, so one build can cost at most two times the limits in `config/agent.toml`.

To start it, open a second terminal in the project folder and run:

```
python -m uv run --env-file .env python -m build_fixer.backend.worker
```

To see the last ten jobs:

```
docker compose exec database psql -U build_fixer -c "SELECT id, run_id, status, tries, error FROM jobs ORDER BY id DESC LIMIT 10"
```

To read the report of job 1:

```
docker compose exec database psql -U build_fixer -At -c "SELECT report FROM jobs WHERE id = 1"
```

### Costs

The worker saves for each try what it has used: model calls, tokens, cost, time and how it ended. It also does this for a try that failed, because its money is spent too. To see the costs, start the database and run:

```
python -m uv run --env-file .env python -m build_fixer.backend.costs
```

The cost is the normal price from `config/agent.toml`. The free plan of Groq charges nothing. Three things are missing in this table:

- Jobs from before 2026-12-30, when this table was added.
- Runs without the worker: `python -m build_fixer.agent` prints its own cost, and the [evaluation](evaluation/README.md) saves its costs in its results.
- A try that ended because the PC turned off, and the tokens of a question that the model did not answer correctly or in time.

## Monitoring

One page in Grafana shows if the backend and the worker are running, the waiting jobs, the costs, the time and the result of each try, and warnings.

```mermaid
flowchart LR
    backend & worker -- live numbers, OpenTelemetry --> prometheus[(Prometheus)]
    worker -- cost and result of each try --> database[(PostgreSQL)]
    prometheus --> grafana[Grafana page]
    database --> grafana
```

The monitoring is optional and starts separately. Everything else works the same without it: the costs are in the database anyway, and only the live numbers of that time are missing.

To set it up, write a `MONITORING_PASSWORD` in `.env` and start the backend once, so that the tables exist. Then run:

```
docker compose up -d --wait grafana
```

Open **http://localhost:3000**. You do not need to sign in to look. To stop only the monitoring:

```
docker compose stop grafana prometheus
```

| Guard | What it does | Where |
| --- | --- | --- |
| Local only | Grafana and Prometheus can be reached only from this computer | `compose.yaml` |
| Own database user | Grafana can read the numbers of the jobs, but not the reports or errors, and can change nothing | `infra/monitoring/reader.sql` |
| No private text | The live numbers hold only counts and times, never a log, a name or a key | `metrics.py` |
| Little memory | At most 256 MB for Prometheus and 512 MB for Grafana. In our test they used about 40 and 400 MB | `compose.yaml` |

There are four warnings, in `infra/monitoring/alerts.yml`: jobs wait but the worker is off, a job runs too long, the database does not answer, and a message was refused. They are shown only on the page. Nobody gets an email.

## GitHub App and messages

This is needed once, for a repository that the agent may fix:

1. **Protect the main branch** with a rule that asks for a pull request and one approval. Do this first, see [Pull requests](#pull-requests).
2. **Open a channel** on [smee.io](https://smee.io/new). It passes GitHub's messages on to this computer. It is free, and only for development.
3. **Create a GitHub App.** The webhook address is the smee address, and the secret is `GITHUB_WEBHOOK_SECRET`. Permissions: Actions read-only, Contents and Pull requests read and write. Event: Workflow run.
4. **Create a private key** for the App, keep the file outside this folder, and install the App only on the repositories in `ALLOWED_REPOSITORIES`.

Then run this in a terminal of its own, next to the backend and the worker:

```
npx smee-client@3.1.1 --url YOUR_SMEE_ADDRESS --target http://127.0.0.1:8000/webhook
```

Version 3.1.1 works with Node 18 and newer. Newer versions need Node 20.18 or newer. Everybody who knows the smee address can read the messages, so keep it private.

## Live test

On 2026-12-29, the whole way ran once on a Windows PC with 8 GB of memory, with the real GitHub, the real model `openai/gpt-oss-120b` and Docker Desktop:

| Step | Result |
| --- | --- |
| Broken build | [Pull request 3](https://github.com/rajeev883/build-fixer-sample-app/pull/3) of the sample app: the tax was calculated before the discount |
| Cause | Correct, with two lines from the log |
| Tests in the sandbox | 1 failed, 17 passed without the fix, and 18 passed with it |
| Fix | [Pull request 4](https://github.com/rajeev883/build-fixer-sample-app/pull/4): one line, opened by the App, all four checks green |
| Used | 4 model calls, $0.0038 at the normal price |

**What this does not show:** it is one build with one kind of failure. The last commit held the mistake, and the agent sees the last commits, so this was an easy case. The search for missed builds and the second try after a problem were tested only with automatic tests.

## Evaluation

30 builds that are broken on purpose measure how often the agent is right. [evaluation/README.md](evaluation/README.md) explains the builds, the scores and how to run it, and shows the results of the first round.

## AI model

`config/agent.toml` is the one place that names the AI model, its price, the limits for one build and how much text the model may see. To use another model, change that file and not the code.

| Guard | What it does | Code |
| --- | --- | --- |
| Limits | Stops the agent after a set number of model calls or a set cost | `limits.py`, `budget.py` |
| Strict config | Refuses a missing, wrong or misspelled setting, so a limit cannot be switched off by a typing mistake | `config.py` |
| Hidden key | The key comes from `.env` and is not shown when the settings are printed | `model.py` |

The files are in `src/build_fixer/agent/`, and their tests are in `tests/agent/`.

To check your Groq key, run this. It asks the model one short question:

```
python -m uv run --env-file .env python scripts/model_check.py
```

**Amazon Bedrock** is prepared, but it was never run against AWS, because it costs money. It needs its own package (`python -m uv sync --extra bedrock`), AWS keys, and a new `provider`, `name` and price in `config/agent.toml`.

## Automatic checks

GitHub runs thirteen checks on every pull request and on every change to the main branch. They are defined in `.github/workflows/`. The last three also run every Monday, because a new hole can be found in code that nobody has changed.

| Check | Tool | What it looks for |
| --- | --- | --- |
| Lint | Ruff | Common mistakes, risky code and untidy formatting |
| Types | mypy | Values of the wrong type, such as text where a number is needed |
| Tests | pytest | Code that does not do what the tests expect |
| Tests on Windows | pytest | The same tests on Windows, because the project runs on a Windows PC |
| Sandbox | pytest, Docker | Ways out of the sandbox, tried in real containers |
| Database | pytest, PostgreSQL | Mistakes in the job queue, tried on a real database |
| Monitoring | pytest, Prometheus, Grafana | Pictures without numbers, wrong warnings, and too many rights for Grafana |
| Kubernetes | pytest, kind | Mistakes in the files for Kubernetes, tried in a real cluster: a new database pod, a stranger in the network, too many rights |
| Terraform | Terraform, ShellCheck | Mistakes in the files for the AWS server. It uses a fake AWS and creates nothing |
| Secret scan | Gitleaks | Keys and passwords in any commit, old ones included |
| Known holes | Trivy | Published security holes in our packages, and mistakes in our Dockerfile |
| Images of others | Trivy | The same in the images that we use. It only writes a report and never turns red because of a hole |
| Build, test and scan | Docker, pytest, Trivy | An [image of the backend](#docker-image) that does not start, has too many rights or has a published hole |

On the main branch, one more job then publishes the image.

You do not need to run them on your own computer. If you want to, install [uv](https://docs.astral.sh/uv/) once with `python -m pip install uv`, then run these in the project folder:

```
python -m uv run ruff check
python -m uv run ruff format
python -m uv run mypy
python -m uv run pytest
```

The first run also creates a `.venv` folder with the right versions of the tools. `ruff format` tidies the files for you. The secret scan runs only on GitHub. The sandbox tests need Docker: `python -m uv run pytest -m docker`. The database tests need the running database: `python -m uv run --env-file .env pytest -m database`.

## Settings and secrets

`.env.example` lists the names of the settings the project will need. These are in use:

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

## More

- [Security check](docs/security.md)
- [Decisions and the reasons for them](docs/decisions.md)
- [Changelog](CHANGELOG.md)
