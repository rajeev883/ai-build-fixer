# AI Build-Fixer

An AI agent that finds out why a CI/CD build failed, writes a fix, tests it safely, and opens a pull request for a person to approve.

> **Status: stage 0 (setup).** The agent does not exist yet. This repository holds the folder structure, the documents and the automatic checks.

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

These rules are the design. Each one will be linked to its code and tests as it is built.

## Folders

| Folder | What it is for | Stage |
| --- | --- | --- |
| `src/build_fixer/mcp_server/` | MCP server with the tools the agent uses | 1 |
| `src/build_fixer/agent/` | Agent that explains the failure and writes the fix | 2, 3 |
| `src/build_fixer/sandbox/` | Runs tests in an isolated Docker container | 3 |
| `src/build_fixer/backend/` | Webhook, queue and approval | 4 |
| `tests/` | Automatic tests | 0 onwards |
| `evaluation/` | 30 builds broken on purpose, and the results | 5 |
| `infra/` | Monitoring, Terraform and Kubernetes | 6, 7 |
| `docs/` | Decisions and other documents | 0 onwards |

## Stages

- [ ] 0. Repository, folder structure, CI, sample app to break
- [ ] 1. MCP server with the read-only tools
- [ ] 2. Agent that explains a failure, with no fixing yet
- [ ] 3. Docker sandbox and fix writing
- [ ] 4. Pull requests, webhook, queue and approval
- [ ] 5. Evaluation on 30 builds broken on purpose
- [ ] 6. Monitoring, cost tracking and a security check
- [ ] 7. Terraform, Kubernetes and a short AWS demo
- [ ] 8. Final README, architecture diagram, demo video

## Automatic checks

GitHub runs four checks on every pull request and on every change to the main branch. They are defined in `.github/workflows/checks.yml`.

| Check | Tool | What it looks for |
| --- | --- | --- |
| Lint | Ruff | Common mistakes, risky code and untidy formatting |
| Types | mypy | Values of the wrong type, such as text where a number is needed |
| Tests | pytest | Code that does not do what the tests expect |
| Secret scan | Gitleaks | Keys and passwords in any commit, old ones included |

You do not need to run them on your own computer. If you want to, install [uv](https://docs.astral.sh/uv/) once with `python -m pip install uv`, then run these in the project folder:

```
python -m uv run ruff check
python -m uv run ruff format
python -m uv run mypy
python -m uv run pytest
```

The first run also creates a `.venv` folder with the right versions of the tools. `ruff format` tidies the files for you. The secret scan runs only on GitHub.

## Settings and secrets

`.env.example` lists the names of the settings the project will need. Nothing has to be filled in during stage 0.

When a stage needs them, copy `.env.example` to `.env` and put the real values in `.env`. Git ignores `.env`, so it stays on your computer. Never put a real key in `.env.example`, in code or in a screenshot.

## More

- [Decisions and the reasons for them](docs/decisions.md)
- [Changelog](CHANGELOG.md)
