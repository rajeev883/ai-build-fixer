# Changelog

Important changes to this project are written here, newest first.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- MCP server with its first tool, `list_failed_runs`. It only reads from GitHub.
- Second tool, `get_run_logs`: the logs of the failed jobs in a run, with secrets removed and only the end shown.
- Last read-only tools: `read_file`, `search_code` and `get_recent_changes`. Files that usually hold secrets are not shown.
- `scripts/live_check.py`, which tries every tool on the real GitHub.
- The tests now also run on Windows.
- Stage 1 is done: on 2026-12-28, all five tools passed the live test on a Windows PC with a read-only token.
- `config/agent.toml`: one file for the AI model, its price and the limits for one build.
- Connection to Groq, with a prepared but not yet tried option for Amazon Bedrock.
- A count of model calls and cost for each build, checked before every call.
- `scripts/model_check.py`, which asks the real model one short question.
- The agent, built with LangGraph. It explains a failed build, and normal code checks that its proof is really in the log.
- `python -m build_fixer.agent`, which explains the newest failed build and prints a report.
- Protection against orders hidden in a log, title, commit message or code, with tests.
- Two live tests with the real model, which run only with `pytest -m live`.
- Stage 2 is done: on 2026-12-28, the agent found the right cause of our broken build on a Windows PC with the real model `openai/gpt-oss-120b`. It also did so with a neutral title and with false orders in the log. Each run used 3 or 4 model calls. This is one kind of failure only, and each case ran once.
- Docker sandbox: runs the tests of a repository without internet, without secrets and with limits on memory, processor, processes and time.
- Sixth tool, `run_tests_in_sandbox`.
- `config/sandbox.toml`: the limits of the sandbox and the command that it runs.
- `python -m build_fixer.sandbox`, which sets up the sandbox, and `scripts/live_check.py --sandbox`, which tries it on the real sample app.
- A sixth automatic check, which attacks the sandbox in real Docker containers.
- The agent suggests a fix: a small change in one Python file, checked by normal code.
- Protected files, which the agent may never change: tests, workflow files, settings for the checks and files that hold secrets.
- The agent tests its fix in the sandbox, without and with the change, and tries at most twice. The report shows both results.
- `run_tests_in_sandbox` can test the code with one changed file. Nothing changes on GitHub.
- Stage 3 is done: on 2026-12-29, the agent fixed our broken build by itself on a Windows PC, with the real model `openai/gpt-oss-120b` and Docker Desktop. It changed `>` to `>=`, and the tests went from 2 failed, 16 passed to 18 passed, with 5 model calls and $0.0050 at the normal price. This is one kind of failure only, with one tested run, and the title of the build gave a hint.
- Webhook receiver, `python -m build_fixer.backend`. It takes messages from GitHub about failed builds and saves one job for each build in PostgreSQL.
- Worker, `python -m build_fixer.backend.worker`. It takes one job at a time, runs the agent and saves the report. A job gets at most two tries.
- When the backend starts, it looks for failed builds that it missed.
- Seventh tool, `open_fix_pull_request`. It opens a pull request on a new branch, only for a change that the sandbox has proven. A person must merge it.
- Connection to a GitHub App, with a short-lived key for each pull request. New settings `GITHUB_APP_ID` and `GITHUB_APP_PRIVATE_KEY_PATH`.
- The worker opens a pull request after a proven fix. The report shows its address, or why there is none.
- Stage 4 is done: on 2026-12-29, a message from GitHub about a broken build led to a tested pull request on a Windows PC, with the real model `openai/gpt-oss-120b`. The tests went from 1 failed, 17 passed to 18 passed, with 4 model calls and $0.0038 at the normal price. This is one build with one kind of failure, and the mistake was in the last commit.
- 30 builds of the sample app that are broken on purpose, with their logs and the right answers, in `evaluation/`. 10 of them stay hidden until the end.
- `python -m build_fixer.evaluation`, which runs the agent on the broken builds, saves each result and counts the scores. It can stop and continue later.
- The backend ignores branches that start with `case/`, so these builds never use up the budget.
- Results of round 1 with 20 builds: right cause in 17, a proven fix in 7 of 12, no wrong fix. See `evaluation/README.md`.
- The sandbox also runs lint, formatting and type checks, and a fix must pass all of them.
- The agent sees every failed step of a job and the steps after it, and not only the last one with an error.
- The prompt explains each kind of problem.
- `compose.yaml`, which starts PostgreSQL on this computer.
- The worker saves the model calls, tokens, cost, time and result of every try, also when it fails. `python -m build_fixer.backend.costs` shows them.
- Monitoring: the backend and the worker send live numbers to Prometheus with OpenTelemetry, and one Grafana page shows them with the costs from the database. It starts separately, with `docker compose up -d --wait grafana`.
- Four warnings on that page, for example when jobs wait but the worker is off.
- New settings `MONITORING_PASSWORD` and `METRICS_URL`, and an eighth automatic check, which tests the page and the warnings.
- Security check: `docs/security.md` links every safety rule to its code and tests, and names six gaps.
- Four of these gaps are closed: secrets are also removed from code, changes and commit messages, keys of more services are found, and a fix may not touch more kinds of files or switch off checks with more kinds of comments. This came after the final evaluation round.
- Two more automatic checks with Trivy, for known holes in our packages and in the images we use. They also run every Monday.
- New settings `GITHUB_WEBHOOK_SECRET` and `DATABASE_PASSWORD`.
- A seventh automatic check, which tests the job queue on a real PostgreSQL.
- Docker image of the backend. GitHub Actions builds it, sends it test messages, scans it with Trivy and publishes it after each change to the main branch. New setting `BACKEND_HOST`, which only the image uses.
- Files for Kubernetes: the backend and a database run in a small cluster on this computer, made by kind. An automatic check tries them in a real cluster. On 2026-12-30, they also ran on a Windows PC.
- `scripts/kubernetes_secret.py`, which gives Kubernetes only the settings that the backend needs.
- Terraform files for one small AWS server that deletes itself after 4 hours. They are checked with a fake AWS. A rehearsal of `demo.sh` found one mistake, which is repaired: the worker would have looked for its key under the path of the PC.
- Architecture diagram in the README, a setup guide in `docs/setup.md`, and the MIT license.
- `docs/questions.md`: 38 questions about the project with short answers.
- Two demo videos, linked in the README: screen recordings of real runs on 2 January 2027, one on a PC and one on AWS. `docs/demo.md` is the plan for recording a new one.

### Changed

- Stage 7 is done: on 2 January 2027, the agent ran on a real AWS server and opened a tested pull request about one minute after the failed build. Then the server was deleted.
- Stage 8 is done: README, architecture diagram and demo video.
- Stage 6 is done: in the live test on a Windows PC, the agent opened a tested pull request at the second try, and the Grafana page showed both tries with their costs. The first try had the right fix, but could not test it on a slow connection.
- Stage 5 is done: the final round with all 30 builds, 10 of them hidden until then. 27 right causes, 16 of 18 working fixes, 11 of 12 correct refusals and one wrong fix. See `evaluation/README.md`.
- Round 2 of the evaluation, with the improved agent and the same 20 builds: 19 of 20 right causes and 11 of 12 working fixes. These are not the final numbers.
- The evaluation names the reason when Groq refuses a request. If the model wrote an unreadable answer, the build gets one more try, and the table says so.
- The README is much shorter. The long guides for each part are now in `docs/`.

### Fixed

- On a slow connection, the sandbox stopped the download of the packages too early, so a good fix was not tested. It now has 7 minutes instead of 3, and the report says when the download took too long.
- The sandbox sometimes called a run "failed" and not "out of memory", because Docker reports the reason late or not at all. A program that is killed before the time limit now always counts as "out of memory".
- A good fix for an import error was not accepted as proven, because the error line names another folder in the sandbox.
- The report left out some special spaces that a model can write, so it showed "100,000paise".
- The MCP server stopped at the start on Windows when a client started it from Git Bash inside VS Code.
- Guards around every tool: allowed repository list, typed inputs, time limits, clear errors and an audit log.
- New setting `AUDIT_LOG_PATH`.
- Folder structure for the MCP server, agent, sandbox, backend, tests, evaluation and infrastructure.
- README with the goal, the safety rules and the stages.
- Decision log in `docs/decisions.md`.
- `.env.example` with setting names only, and a `.gitignore` that keeps `.env` and key files out of Git.
- Automatic checks on every pull request: lint, types, tests and secret scan.
- `pyproject.toml` with the project settings, and `uv.lock` with the exact version of every tool.
- First tests: every part can be imported, and `.env.example` contains no values.
