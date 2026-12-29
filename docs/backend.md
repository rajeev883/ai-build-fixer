# Backend and worker

The backend is a small web server. GitHub sends it a message (a webhook) when a build ends, and it saves a job for each failed build. The [worker](#worker) then does the jobs.

When the backend starts, it also asks GitHub for failed builds that it missed, for example because the PC was off. It looks at the newest 30 failed builds of each repository. Builds from before its very first start get no job.

| Guard | What it does | Code |
| --- | --- | --- |
| Signature | Refuses every message that is not signed with our secret, before reading it | `signature.py` |
| Size limit | Refuses messages over 25 MB, the most that GitHub sends | `app.py` |
| Allowed list | Ignores repositories that are not in `ALLOWED_REPOSITORIES` | `webhook.py` |
| No strangers | Ignores builds with code from a copy (a fork) of the repository | `webhook.py` |
| No endless loop | Ignores branches that start with `build-fixer/`, which will hold the agent's own fixes | `webhook.py` |
| No evaluation builds | Ignores branches that start with `case/`. They are broken on purpose, see [the evaluation](../evaluation/README.md) | `webhook.py` |
| No duplicates | The database refuses a second job for the same attempt of a build | `jobs.py` |
| Local only | The server and the database can be reached only from this computer. Only the [Docker image](deployment.md#docker-image) opens the server to its network | `settings.py`, `compose.yaml` |

The files are in `src/build_fixer/backend/`, and their tests are in `tests/backend/`.

To start it, open Docker Desktop, fill in `.env` (see [Settings and secrets](setup.md#settings-and-secrets)) and run these in the project folder:

```
docker compose up -d --wait database
```

```
python -m uv run --env-file .env python -m build_fixer.backend
```

Press Ctrl+C to stop the backend. `docker compose stop` stops the database and keeps the jobs.

## Worker

The worker takes one waiting job at a time, runs the [agent](agent.md) and saves its report in the database. It is a program of its own, so a slow job never stops the backend from receiving messages.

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

## Costs

The worker saves for each try what it has used: model calls, tokens, cost, time and how it ended. It also does this for a try that failed, because its money is spent too. To see the costs, start the database and run:

```
python -m uv run --env-file .env python -m build_fixer.backend.costs
```

The cost is the normal price from `config/agent.toml`. The free plan of Groq charges nothing. Three things are missing in this table:

- Jobs from before 2026-12-30, when this table was added.
- Runs without the worker: `python -m build_fixer.agent` prints its own cost, and the [evaluation](../evaluation/README.md) saves its costs in its results.
- A try that ended because the PC turned off, and the tokens of a question that the model did not answer correctly or in time.
