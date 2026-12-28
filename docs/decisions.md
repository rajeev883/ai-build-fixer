# Decisions

Each entry says what we chose, why, and what else we could have done. New entries go at the end of the "Decided" part. If we change our mind, we add a new entry and keep the old one.

## Decided

### 1. Two separate public repositories

**Date:** 2026-12-28

**Choice:** `ai-build-fixer` holds the agent. `build-fixer-sample-app` is a small app that we break on purpose.

**Why:**

- Broken builds never turn the main project red.
- The agent needs access only to the sample app, not to its own code.
- Both are public, so recruiters can read them, and standard GitHub Actions runners are free on public repositories.

**Other option:** one repository with the sample app in a folder. It is simpler to set up, but the agent would then need write access to the repository that holds its own code and safety rules.

### 2. Run on a PC, with only a short AWS demo

**Date:** 2026-12-28

**Choice:** the project runs on a Windows PC with 8 GB of RAM. AWS is used only for a short recorded demo and then switched off.

**Why:** the budget is close to zero, and a server that runs all day costs money even when nobody uses it. The parts must start separately so that they fit in 8 GB.

**Other option:** hosting it all day on AWS. Visitors could try it live, but it would cost money every month and need constant care.

### 3. One Python package with a folder for each part

**Date:** 2026-12-28

**Choice:** all Python code lives in `src/build_fixer/`, with one folder each for the MCP server, agent, sandbox and backend.

**Why:** the parts can share code and one set of checks, and each can still be started separately. With the `src` folder, tests run against the installed package, which helps to catch packaging mistakes.

**Other option:** a separate package for each part. That suits larger teams, but it means more setup files and more versions to keep in step.

### 4. uv to install packages, with a lock file

**Date:** 2026-12-28

**Choice:** uv installs the Python packages. `uv.lock` records the exact version of each one.

**Why:** GitHub and every computer get the same versions, so a new release of a tool cannot turn our checks red by surprise. uv is free and fast.

**Other option:** pip with a `requirements.txt` file. It comes with Python, but it needs extra steps to lock every version.

### 5. Ruff, mypy and pytest as the code checks

**Date:** 2026-12-28

**Choice:** Ruff checks style and common mistakes, mypy checks types in strict mode, and pytest runs the tests.

**Why:** Ruff does the work of several older tools in one. Strict types are easy to keep from the first day and hard to add later. They also fit the MCP tools, which need typed inputs.

**Other option:** Flake8, Black and isort in place of Ruff. They work well, but that is three tools to set up.

### 6. Gitleaks to look for secrets

**Date:** 2026-12-28

**Choice:** Gitleaks scans the whole Git history on every pull request. GitHub's own secret scanning and push protection are also on.

**Why:** GitHub's scanning mainly knows the key formats of large providers. Gitleaks also has general rules for passwords and keys, and it shows a red check on the pull request. We download the program directly and compare its checksum, so a changed file is refused.

**Good to know:** the author of Gitleaks now adds only security fixes and works on a new tool, Betterleaks. Gitleaks does what we need today. We will look at this again in stage 6. No scanner finds every secret, so keys must still stay in `.env`.

**Other option:** only GitHub's own scanning. It needs no setup, but it does not add a check to our pull requests.

### 7. Actions pinned to a commit ID

**Date:** 2026-12-28

**Choice:** the workflow names each action by its full commit ID, not only by a version such as `v7`. The workflow can only read the code.

**Why:** a version tag can be moved to different code, and a commit ID cannot. If an action were ever attacked, read-only access limits the damage.

**Other option:** version tags. They are easier to read and update, but we would have to trust that nobody moves them.

### 8. The official MCP SDK, version 2, over standard input and output

**Date:** 2026-12-28

**Choice:** the server uses `MCPServer` from the official Python SDK (`mcp` 2.x). The client starts the server as a program and talks to it through standard input and output (stdio).

**Why:** version 2 is the current one. Many guides still show version 1, where the same class was called `FastMCP`. With stdio there is no open network port to protect, and nothing extra runs on the PC.

**Other option:** MCP over HTTP. Several clients could share one server on another computer, but then we would have to add a login. We can switch later without changing the tools.

### 9. Time limit and audit log in one place

**Date:** 2026-12-28

**Choice:** our server class wraps the one function that every tool call passes through, and adds the time limit and the audit log entry there.

**Why:** a new tool gets both without extra code, so nobody can forget them. Calls with a wrong tool name or wrong inputs are logged too, although they never reach a tool. If the log cannot be written, the call fails, so no call goes unrecorded.

**Other option:** a decorator on each tool. It is a common pattern, but one forgotten line would leave a tool without a guard, and calls with wrong inputs would not be logged.

### 10. A small GitHub client of our own

**Date:** 2026-12-28

**Choice:** we call GitHub's API directly with `httpx2`, the HTTP library that the MCP SDK already installs. The client can only send GET requests, and it does not follow redirects.

**Why:** we need only a few requests, and a client that can only read is easy to check. A redirect could lead to a repository outside the allowed list.

**Other option:** PyGithub, a ready-made library. It covers the whole GitHub API, but it can also write, and it is one more package to trust.

**Good to know:** `list_failed_runs` asks for runs with the result "failure". Runs that were cancelled or ran out of time are not listed. We will look at this again if the evaluation needs them.

### 11. Clean the log, remove secrets, then cut

**Date:** 2026-12-28

**Choice:** `get_run_logs` removes color codes and times first, then secrets, and only then cuts the log to its last lines. If removing secrets fails, the tool shows nothing.

**Why:** a color code can stand in the middle of a secret and hide it. If we cut first, half a secret could be left, and it would no longer look like one. The end of a log is shown because errors are usually there, and a short log costs less when a model reads it.

**Good to know:** we look for known forms of secrets, such as GitHub tokens, AWS key IDs and `password=...`. GitHub also hides the secrets it knows. Neither finds everything, so real secrets should not be printed in a build at all.

**Other option:** a ready-made scanner such as Gitleaks. It knows many more forms, but it is a separate program to start for every log, and it is made to report secrets, not to replace them.

## Still open

### Do we need Redis?

PostgreSQL can also handle a small job queue, which would mean one less program running on an 8 GB PC. **To be decided in stage 4.**
