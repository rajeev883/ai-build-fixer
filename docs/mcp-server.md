# MCP server

The MCP server is the only way the agent reaches GitHub. Only one tool can change something there, and only after a fix is proven.

| Tool | What it does |
| --- | --- |
| `list_failed_runs` | Lists the GitHub Actions runs that ended in failure, newest first |
| `get_run_logs` | Shows the end of the log of each failed job in one run, with the secrets removed |
| `read_file` | Reads a text file, or lists what is in a folder |
| `search_code` | Finds the lines of code that contain a text |
| `get_recent_changes` | Shows the last commits and what they changed |
| `run_tests_in_sandbox` | Runs the tests of one commit in a closed Docker container, see [Sandbox](sandbox.md) |
| `open_fix_pull_request` | Opens a pull request with a proven fix, see [Pull requests](pull-requests.md) |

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

To start the server, fill in `.env` (see [Settings and secrets](setup.md#settings-and-secrets)) and run this in the project folder:

```
python -m uv run --env-file .env python -m build_fixer.mcp_server
```

It then waits for an MCP client, such as our agent, to connect. On its own it shows nothing more. Press Ctrl+C to stop it.

To try the read-only tools on the real GitHub, run this:

```
python -m uv run --env-file .env python scripts/live_check.py
```
