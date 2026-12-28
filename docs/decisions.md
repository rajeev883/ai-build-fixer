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

## Still open

### Do we need Redis?

PostgreSQL can also handle a small job queue, which would mean one less program running on an 8 GB PC. **To be decided in stage 4.**
