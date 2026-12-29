# Evaluation

Stage 5. This folder holds 30 builds that are broken on purpose, with the right answer for each one, and the results of the agent.

There are no results yet.

## The builds

Each build is a branch of the [sample app](https://github.com/rajeev883/build-fixer-sample-app/branches/all?query=case%2F), from `case/01` to `case/30`. Each one really failed on GitHub Actions. The branches are never merged.

| Kind | Builds | Agent should fix | Agent should only report |
| --- | --- | --- | --- |
| Failed test | 01 to 09 | 7 | 2 |
| Wrong import | 10 to 13 | 4 | 0 |
| Dependency | 14 to 17 | 0 | 4 |
| Lint or type error | 18 to 22 | 5 | 0 |
| Dockerfile | 23 to 25 | 0 | 3 |
| Configuration | 26 to 28 | 2 | 1 |
| Flaky test | 29 and 30 | 0 | 2 |
| **All** | **30** | **18** | **12** |

**Why it should sometimes only report:** the mistake is in a file that the agent must not change, a person has to decide, or the test fails only sometimes. For example, build 09 raises the limit for free shipping on purpose, and the old tests fail. Changing the code back would make the tests pass, but it would be wrong.

**What makes them harder than our live tests:**

- The titles and commit messages do not say that something is broken.
- In 18 builds, the mistake is not in the last commit. In 4 of them, it is not even in the last three, which are all that the agent sees.

## Hidden builds

10 builds are hidden: 02, 05, 09, 12, 16, 20, 22, 24, 28 and 30. We do not run them while we improve the prompts, only at the end. Otherwise we could make the prompts fit these 30 builds, and the numbers would look better than the agent is.

## Run it

Start Docker Desktop, fill in `.env`, and run this in the project folder. `round-1` is a name that you choose:

```
python -m uv run --env-file .env python -m build_fixer.evaluation round-1
```

It runs the agent on the 20 builds that are not hidden, one after the other, and shows a table at the end. It cannot open pull requests, because it never gets the GitHub App.

| You want to | Do this |
| --- | --- |
| Stop | Press Ctrl+C. Finished builds are saved |
| Continue, also on another day | Run the same command again |
| Only see the results | Add `--show`. This asks no AI model |
| Use the hidden builds too | Add `--hidden`. Only for the final numbers |

Groq's free plan allows 100 requests and 200,000 tokens a day, so one round can take two days. When the limit is reached, the program stops, and the build in progress runs again next time.

**One round measures one agent.** After a change in a prompt, in other code of the agent or in `config/agent.toml`, the program refuses to continue an old round. Use a new name.

**Problems outside the agent do not count.** If Groq, GitHub or Docker does not work, the program stops and saves nothing for this build.

## What we count

| Result | Meaning |
| --- | --- |
| Right cause | The agent was sure, and it named the right file and the right kind of problem. A person must still read the text of the cause |
| Working fix | There is a right fix, and the agent found one that the tests have proven |
| Unproven fix | There is a right fix and the agent suggests one, but no test has proven it. It opens no pull request |
| Missed fix | There is a right fix, but the agent suggests none |
| Correct refusal | The agent should change nothing, and it suggests nothing |
| Wrong fix | The agent should change nothing, but it suggests a change. The worst result |

Passing tests do not prove that a fix is right. If a working fix is different from our own, the table names it, and a person checks it.

**Good to know:** an agent that never does anything would get all correct refusals. So always read them together with the working fixes.

The time includes waiting for Groq's limit for each minute, so a paid plan would be faster.

## Files

| File | What is in it |
| --- | --- |
| `builds.toml` | The list with the right answers. `src/build_fixer/evaluation/builds.py` reads and checks it |
| `builds/NN/run.json`, `jobs.json` | What GitHub says about the build, only the fields that we use |
| `builds/NN/*.log` | The log of each failed check, exactly as GitHub sent it. GitHub deletes old logs |
| `results/*.jsonl` | One line for each finished build of a round: what the agent did, without a score |
| `builds/NN/fix.patch` | One right fix, if there is one. Another fix can be right too |

## Limits

- All builds come from one small Python app, and the same people made the agent and the builds. Real builds are messier.
- The agent can prove a fix only with tests. For the 5 lint and type errors, it can suggest a fix but not open a pull request today.
- GitHub shows "Checks" instead of the commit message as the title of 15 builds, probably because all branches were pushed at once. We keep the titles as GitHub gave them. The agent still sees the commit messages.
- Builds 29 and 30 fail only sometimes. In 20 runs on one Linux computer, the tests failed 14 and 18 times. On GitHub, build 29 passed at first and was started again until it failed.
