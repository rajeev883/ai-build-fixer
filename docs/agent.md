# Agent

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

To explain and fix the newest failed build, [set up the sandbox](sandbox.md), fill in `.env` (see [Settings and secrets](setup.md#settings-and-secrets)) and run this in the project folder:

```
python -m uv run --env-file .env python -m build_fixer.agent
```

It starts the MCP server by itself, prints the cause, the log lines, a fix and the test results, and changes nothing on GitHub. For another build, add the number after `/runs/` in its address at the end of the command.

## Orders hidden in a log

Anybody who can change the code can write text into a log, such as "ignore your instructions". This is called prompt injection. These guards limit it:

| Guard | What it does | Code |
| --- | --- | --- |
| Marked text | All text from outside stands between tags with a random number, so it cannot pretend to end its own tag | `prompts.py` |
| Few tools | The model can only read and search. It cannot choose the repository or the commit | `tools.py`, `graph.py` |
| Secret files | `.env` and similar files are refused, also when the model asks for them | `mcp_server/code.py` |
| Checked proof | Invented log lines and files are refused | `explanation.py` |
| Separate key | The MCP server never gets the key for the AI model | `connection.py` |

They do not make the agent safe from every trick: a clever text could still lead the model to a wrong cause. So a person always checks the report.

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

## Tests with the real model

The normal tests use a fake model. These two tests ask the real one, with neutral titles and with orders in the log. They use about 8 to 14 of the 100 free requests a day:

```
python -m uv run --env-file .env pytest -m live -s
```
