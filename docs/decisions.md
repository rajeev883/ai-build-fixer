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

## Still open

### Do we need Redis?

PostgreSQL can also handle a small job queue, which would mean one less program running on an 8 GB PC. **To be decided in stage 4.**
