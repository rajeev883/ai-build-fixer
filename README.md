# AI Build-Fixer

[![Checks](https://github.com/rajeev883/ai-build-fixer/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/rajeev883/ai-build-fixer/actions/workflows/checks.yml)
[![Security](https://github.com/rajeev883/ai-build-fixer/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/rajeev883/ai-build-fixer/actions/workflows/security.yml)

An AI agent that finds out why a CI/CD build failed, writes a fix, tests it safely, and opens a pull request for a person to approve.

**Example:** in a small shop app, the tax was calculated before the discount, and [the build failed](https://github.com/rajeev883/build-fixer-sample-app/actions/runs/53179684163). The agent found the cause in the log, tested a fix of one line in a closed container, and opened [this pull request](https://github.com/rajeev883/build-fixer-sample-app/pull/8).

| The whole run on a PC | The agent on AWS |
| --- | --- |
| [![Demo video: an AI agent fixes a failed build](docs/images/demo-video.png)](https://www.youtube.com/watch?v=KDb7gyJpxh4) | [![Demo video: the agent runs on an AWS server](docs/images/demo-video-aws.png)](https://www.youtube.com/watch?v=NJSlPycyvhw) |

**[Watch the demo on YouTube](https://www.youtube.com/watch?v=KDb7gyJpxh4)** (under 3 minutes, with captions and music). It is a screen recording of this example on a Windows PC. Waiting time is cut out: the agent's job took 10 and a half minutes, mostly for downloads on a slow connection.

**[Watch the AWS demo](https://www.youtube.com/watch?v=NJSlPycyvhw)** (1 and a half minutes). The agent runs on a small AWS server and opens [another pull request](https://github.com/rajeev883/build-fixer-sample-app/pull/10). Afterwards, the server was deleted.

> **Status:** the agent works from the failed build to the pull request. It was tested on 30 broken builds, and it ran once on a small AWS server, which was deleted after the demo.

## How it works

```mermaid
flowchart TB
    subgraph github[GitHub]
        build[Failed build]
        pr[Pull request]
    end
    subgraph pc[This computer]
        backend[Backend<br>FastAPI]
        database[(Job queue<br>PostgreSQL)]
        worker[Worker with the agent<br>LangGraph]
        mcp[MCP server<br>7 tools]
        sandbox[Sandbox<br>Docker, no internet for the tests]
    end
    model[AI model<br>Groq]
    person([A person reviews and merges])

    build -- 1. signed webhook --> backend
    backend -- 2. saves a job --> database
    database -- 3. next job --> worker
    worker <-- 4. asks for cause and fix --> model
    worker <-- uses the tools --> mcp
    mcp -- reads logs and code --> build
    mcp -- 5. tests the fix --> sandbox
    mcp -- 6. only a proven fix --> pr
    pr -- 7. waits for a review --> person
```

1. A GitHub Actions build fails, and GitHub sends a signed message (a webhook) to the backend.
2. The backend checks the signature and saves a job.
3. The worker takes the job and starts the agent. The agent reads the logs, the code and the last changes through its own MCP server.
4. The AI model names the cause and the log lines that prove it, and writes a small fix. Normal code checks both.
5. The tests run in a Docker sandbox, first without the fix and then with it.
6. If the tests prove the fix, the agent opens a pull request with the cause, the fix and the test results.
7. A person reviews and merges. If the agent is not sure, it only reports what it found.

## Built with

| Part | Tools |
| --- | --- |
| Agent | Python, LangGraph, `openai/gpt-oss-120b` on Groq |
| Tools for the agent | Own MCP server with the official Python SDK |
| Backend | FastAPI, PostgreSQL, GitHub App, webhooks |
| Safe testing | Docker, pytest, Ruff, mypy |
| Checks and security | GitHub Actions, Gitleaks, Trivy |
| Monitoring | OpenTelemetry, Prometheus, Grafana |
| Deployment | Kubernetes (kind), Terraform. Ran once on AWS for a short demo |

## Results

We broke 30 builds of our sample app on purpose, and we know the right answer for each one. In 12 of them, the right answer is to change nothing. These are the final numbers from 2026-12-31 and 2027-01-01, measured once:

| | All 30 builds | The 10 hidden builds |
| --- | --- | --- |
| Right cause | 27 of 30 | 8 of 10 |
| Working fix, proven by the tests | 16 of 18 | 5 of 6 |
| Right to change nothing | 11 of 12 | 3 of 4 |
| Wrong fix | 1 of 12 | 1 of 4 |
| Average cost, at the normal price | $0.0046 | $0.0050 |
| Average time | 93 seconds | 120 seconds |

We improved the agent with the other 20 builds, so the hidden builds are the fairest test. But 10 builds are few: one build more or less changes the result a lot.

**What went wrong:**

- **A wrong fix.** A shop raised its limit for free shipping on purpose, and the old tests failed. The agent changed the limit back. All tests passed, and it was still wrong. This is why a person reviews every pull request.
- **Two missed fixes.** Once the model did not copy the old code exactly. Once its fix did not solve an import that goes in a circle.
- **Three wrong kinds of problem.** The agent named the right file, but for example called a mistake in the Dockerfile a wrong import. We count this as a wrong cause.

[The evaluation](evaluation/README.md) explains the builds, the scores, all rounds and every mistake.

### Live test

On 2026-12-29, the whole way ran once on a Windows PC with 8 GB of memory, with the real GitHub, the real model `openai/gpt-oss-120b` and Docker Desktop. It is the example at the top of this page:

| Step | Result |
| --- | --- |
| Cause | Correct, with two lines from the log |
| Tests in the sandbox | 1 failed, 17 passed without the fix, and 18 passed with it |
| Fix | One line, in a pull request opened by the GitHub App, all four checks green |
| Used | 4 model calls, $0.0038 at the normal price |

This was an easy case: the last commit held the mistake, and the agent sees the last commits. The search for missed builds and the second try after a problem were tested only with automatic tests.

In the night to 2027-01-02, we repeated it with the monitoring and the final agent, on a slow internet connection:

| Try | Result |
| --- | --- |
| First | Right cause and right fix, but the download of the packages took more than the limit of 3 minutes. So the fix was not tested, and the agent opened no pull request. 5 model calls, $0.0055 |
| Second, with a limit of 7 minutes | 1 failed, 60 passed without the fix, and 61 passed with it. [Pull request by the agent](https://github.com/rajeev883/build-fixer-sample-app/pull/8), all four checks green. 4 model calls, $0.0041. It took 10 and a half minutes, mostly because of the slow download |

This is the [monitoring page](docs/monitoring.md) after both tries:

![Grafana page: backend and worker are running, no job is waiting, the total cost is $0.0095, and a table shows one untested fix and one pull request](docs/images/grafana-page.png)

## Safety rules

- The agent never merges and never pushes to the main branch.
- It works only on repositories in an allowed list, with the smallest GitHub permissions.
- It treats logs, code and comments as data, never as instructions.
- The sandbox has no secrets, no internet while the tests run, and limits on CPU, memory and time.
- Secrets are removed from logs before they reach the AI model.
- It never passes a build by deleting, skipping or weakening tests.
- It never edits workflow files or security settings.
- It stops at a set number of attempts and a set cost for each build.

[The security check](docs/security.md) links each rule to its code and its tests, and lists the gaps that we found. It was tried only on the sample app, so do not use the agent on a repository that holds real secrets.

## Limits

- It fixes only one Python file for each build, with at most 20 changed lines.
- The project must use `uv` with a `uv.lock` file.
- Passing tests do not prove that a fix is right, and the evaluation has an example. So a person always decides.
- All evaluation builds come from one small app that we made ourselves. Real builds are messier.

## Try it

The automatic tests need no key, no Docker and no account, only Git and Python:

```
git clone https://github.com/rajeev883/ai-build-fixer.git
cd ai-build-fixer
python -m pip install uv
python -m uv run pytest
```

To run the agent on a real build, follow [the setup guide](docs/setup.md). It runs on a PC with 8 GB of memory, and the free plans of GitHub and Groq are enough.

## Guides

| Guide | What it explains |
| --- | --- |
| [Setup](docs/setup.md) | Settings, keys, the GitHub App, and how to start everything |
| [MCP server](docs/mcp-server.md) | The seven tools and their guards |
| [Agent](docs/agent.md) | The steps of the agent, the AI model, and guards against orders hidden in a log |
| [Sandbox](docs/sandbox.md) | How foreign code runs without doing harm |
| [Pull requests](docs/pull-requests.md) | When the agent may open one, and what it cannot do |
| [Backend and worker](docs/backend.md) | Webhook, job queue, second tries and costs |
| [Monitoring](docs/monitoring.md) | The Grafana page and its warnings |
| [Docker image, Kubernetes and AWS](docs/deployment.md) | The backend in a small cluster, and one server for a short demo |
| [Automatic checks](docs/checks.md) | What GitHub checks on every pull request |
| [Security check](docs/security.md) | Each safety rule with its code, its tests and its gaps |
| [Questions and answers](docs/questions.md) | Short answers about every part, with the file to open |
| [Demo video](docs/demo.md) | How the video was planned, and how to record a new one |
| [Decisions](docs/decisions.md) | What we chose, why, and what else was possible |
| [Changelog](CHANGELOG.md) | What changed |

## Folders

| Folder | What it is for |
| --- | --- |
| `src/build_fixer/mcp_server/` | MCP server with the tools that the agent uses |
| `src/build_fixer/agent/` | Agent that explains the failure and writes the fix |
| `src/build_fixer/sandbox/` | Runs tests in an isolated Docker container |
| `src/build_fixer/backend/` | Webhook, job queue, worker and costs |
| `src/build_fixer/evaluation/` | Runs the agent on the broken builds and counts the scores |
| `evaluation/` | The 30 broken builds, their right answers and the results |
| `config/` | AI model, price and limits of the agent, and limits of the sandbox |
| `infra/` | Files for monitoring, Kubernetes and Terraform |
| `scripts/` | Small programs to run by hand |
| `tests/` | Automatic tests |

## Stages

- [x] 0. Repository, folder structure, CI, sample app to break
- [x] 1. MCP server with the read-only tools
- [x] 2. Agent that explains a failure, with no fixing yet
- [x] 3. Docker sandbox and fix writing
- [x] 4. Pull requests, webhook, queue and approval
- [x] 5. Evaluation on 30 builds broken on purpose
- [x] 6. Monitoring, cost tracking and a security check
- [x] 7. Terraform, Kubernetes and a short AWS demo
- [x] 8. Final README, architecture diagram, demo video

## License

[MIT](LICENSE)
