# Evaluation

Stage 5. This folder holds 30 builds that are broken on purpose, with the right answer for each one. The program that runs the agent on them comes next.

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

## Files

| File | What is in it |
| --- | --- |
| `builds.toml` | The list with the right answers. `src/build_fixer/evaluation/builds.py` reads and checks it |
| `builds/NN/run.json`, `jobs.json` | What GitHub says about the build, only the fields that we use |
| `builds/NN/*.log` | The log of each failed check, exactly as GitHub sent it. GitHub deletes old logs |
| `builds/NN/fix.patch` | One right fix, if there is one. Another fix can be right too |

## Limits

- All builds come from one small Python app, and the same people made the agent and the builds. Real builds are messier.
- The agent can prove a fix only with tests. For the 5 lint and type errors, it can suggest a fix but not open a pull request today.
- GitHub shows "Checks" instead of the commit message as the title of 15 builds, probably because all branches were pushed at once. We keep the titles as GitHub gave them. The agent still sees the commit messages.
- Builds 29 and 30 fail only sometimes. In 20 runs on one Linux computer, the tests failed 14 and 18 times. On GitHub, build 29 passed at first and was started again until it failed.
