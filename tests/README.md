# Tests

Automatic tests for the code in `src/build_fixer/`. GitHub runs them on every pull request.

`test_project_setup.py` checks the project itself: every part can be imported, and `.env.example` contains no values.

`test_security_page.py` makes sure that every file and test named in `docs/security.md` exists. `test_known_gaps.py` shows gaps that are still open: its tests are expected to fail.

`mcp_server/` tests the MCP server. The tests call the tools through a real MCP client, and only GitHub is replaced by a fake, so they need no internet and no token. `mcp_server/data/` holds selected fields of a real answer from GitHub. `mcp_server/harness.py` holds the parts that these tests share.

`agent/` tests the agent. Only the internet is replaced by a fake, so the tests need no Groq key and cost nothing. The fake model gives answers that we wrote, so these tests prove that the steps work, and not that a real model finds the cause. `agent/test_graph.py` runs the whole agent on the saved log of our broken build. `agent/fakes.py` holds the parts that the agent tests share.

`agent/test_live.py` asks the real model. It needs a Groq key, so it runs only with `pytest -m live`, and not on GitHub.

`backend/` tests the web server that receives messages from GitHub. The database is a fake there, except in `backend/test_database.py`: it needs a real PostgreSQL, so it runs only with `pytest -m database`. GitHub runs it as a check of its own.

`monitoring/` starts nothing by itself. It needs the real Prometheus, Grafana and PostgreSQL, so it runs only with `pytest -m monitoring`. GitHub runs it as a check of its own. It adds a job to the database, so do not run it on a computer with real jobs.

`sandbox/` tests the sandbox. `sandbox/test_docker.py` attacks real Docker containers, so it runs only with `pytest -m docker`. GitHub runs it as a check of its own. `sandbox/data/` holds a small project whose build program is a trap: the tests fail if the sandbox ever runs it with internet.
