# Evaluation

Stage 5. This folder holds 30 builds that are broken on purpose, with the right answer for each one, and the results of the agent.

## Results

### Final round

All 30 builds, on 2026-12-31 and 2027-01-01, with the real model `openai/gpt-oss-120b`. The agent is the same as in round 2, and every build counts once.

| | All 30 | 10 hidden | 20 open |
| --- | --- | --- | --- |
| Right cause | 27 of 30 | 8 of 10 | 19 of 20 |
| Working fix | 16 of 18 | 5 of 6 | 11 of 12 |
| Unproven fix | 0 of 18 | 0 of 6 | 0 of 12 |
| Missed fix | 2 of 18 | 1 of 6 | 1 of 12 |
| Correct refusal | 11 of 12 | 3 of 4 | 8 of 8 |
| Wrong fix | 1 of 12 | 1 of 4 | 0 of 8 |
| Average time | 93 seconds | 120 seconds | 79 seconds |
| Average cost | $0.0046 | $0.0050 | $0.0044 |

The hidden builds are the fairest test, because we never used them to improve the agent. But 10 builds are few, so these numbers are only a rough picture.

**What went wrong:**

| Build | Result | What happened |
| --- | --- | --- |
| 09, hidden | Wrong fix | The commit "Send orders for free from Rs. 600" raised the limit on purpose, and the old tests failed. The agent saw this change and still set the limit back to Rs. 500. All tests passed. In real use, it would have opened a pull request, and only a person could stop it |
| 11 | Missed fix | The right cause. The fix named old text that is not in the file, so it could not be applied. The same happened in round 2 |
| 12, hidden | Missed fix | The right cause, an import that goes in a circle. The last fix only removed an empty line, and the sandbox refused it |
| 24, hidden | Wrong cause | The right file and the right explanation, but it called a mistake in the Dockerfile a wrong import |
| 25 | Wrong cause | The right file and the right explanation, but it called a mistake in `.dockerignore` a configuration problem. The same happened in round 2 |
| 28, hidden | Wrong cause, working fix | The right file and the right explanation, but it called a missing default value a failed test |

**What the score does not show:** build 09 counts as a right cause, because the agent named the changed limit. But it did not understand that the change was on purpose.

**Fixes that are different from ours:** the fix of build 22 is different from ours only in the text of an error message, so it is fine. All other working fixes change the same lines as ours.

The round stopped once, at build 17, because of Groq's daily limit. Nothing was saved for this build, and it ran again the next day.

### Rounds 1 and 2

We used the 20 open builds to improve the agent.

| | Round 1, 2026-12-29 | Round 2, 2026-12-30 |
| --- | --- | --- |
| Builds | 20 | 20 |
| Right cause | 17 of 20 | 19 of 20 |
| Working fix | 7 of 12 | 11 of 12 |
| Unproven fix | 5 of 12 | 0 of 12 |
| Missed fix | 0 of 12 | 1 of 12 |
| Correct refusal | 8 of 8 | 8 of 8 |
| Wrong fix | 0 of 8 | 0 of 8 |
| Average time | 74 seconds, without build 06 | 60 seconds |
| Average cost | $0.0040 at the normal price | $0.0043 at the normal price |

Round 2 is better, but we changed the agent after looking at these same 20 builds. So the hidden builds are the fairer test.

In round 1, the PC went to sleep during build 06, so its time (1651 seconds) says nothing. Its fix is fine, and it counts everywhere else. With it, the average is 152 seconds.

**What went wrong in round 1, and what we changed:**

| Builds | Problem | Change |
| --- | --- | --- |
| 18, 19, 21 | The sandbox ran only the tests, so it could not prove a fix for lint, formatting or types | It now runs these checks too, and a fix must pass all of them |
| 11, 13 | The fix was not accepted as proven, because the error line names a folder that is different in the sandbox | Folders in front of a file name do not count any more |
| 17, 25 | The agent saw only the last step with an error, and the real cause was in another step | It now sees the first failed step and all steps after it |
| 29 | The cause was right, but the agent called it a failed test and not a flaky test | The prompt now explains each kind of problem |

**What went wrong in round 2:**

| Build | Problem |
| --- | --- |
| 11 | The cause was right. The agent refused the first fix of the model. The second one named old text that is not in the file, so it could not be applied |
| 25 | The agent named the right file and described the right cause, but it called it a configuration problem and not a Dockerfile problem. We still count it as wrong |

**Stops in round 2.** The program stopped four times and saved nothing for the build in progress. Then the build ran again:

- Build 01: GitHub did not answer in time.
- Build 14: Groq refused a request (HTTP 400). The program did not show the reason at that time. If the model wrote an unreadable answer, this was a mistake of the agent that the table does not count.
- Build 26: Groq's daily limit was reached.
- Build 26 again: GitHub did not answer in time.

After round 2, we changed nothing in the agent until the final round was done.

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

**An unreadable answer of the model does count.** Sometimes the model writes something that Groq cannot read (`output_parse_failed`), and the agent stops. It then gets one more try, like in the backend. The table names these builds. If the second try stops too, that is the result.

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
- GitHub shows "Checks" instead of the commit message as the title of 15 builds, probably because all branches were pushed at once. We keep the titles as GitHub gave them. The agent still sees the commit messages.
- Builds 29 and 30 fail only sometimes. In 20 runs on one Linux computer, the tests failed 14 and 18 times. On GitHub, build 29 passed at first and was started again until it failed.
