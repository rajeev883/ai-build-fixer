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

### 12. Search the code in a downloaded archive

**Date:** 2026-12-28

**Choice:** `search_code` downloads all files of one commit as an archive and searches them in memory. Nothing is saved to disk. It looks for plain text, not for patterns.

**Why:** GitHub's own code search covers only the default branch. Our broken builds are on other branches, so it would show code that is not the code that failed. A search pattern from the model could also be made so slow that it blocks the server, and plain text cannot.

**Good to know:** each search downloads the archive again, at most 20 MB. Files over 1 MB and binary files are skipped, and the answer says how many. A repository can also leave files out of its archives with `export-ignore`, and those are not found.

**Other option:** a full copy of the repository with `git clone`. It would make many searches faster, but we would have to store it, update it and clean it up.

### 13. Hide secret files, but do not change code

**Date:** 2026-12-28

**Choice:** files that usually hold secrets, such as `.env` and `*.pem`, are never shown. All other code is shown exactly as it is, without `remove_secrets()`.

**Why:** `remove_secrets()` would also change normal code such as `token = load_token()`. The agent would then write a fix based on code that does not exist.

**Good to know:** we look only at the file name. A password written inside normal code would be shown to the model, so the agent should work only on repositories without secrets in the code.

**Other option:** remove secrets from code too. It is safer for secrets, but the fixes would often be wrong.

### 14. One config file for the model, with Groq first

**Date:** 2026-12-28

**Choice:** `config/agent.toml` names the model, its price and the limits. We start with `openai/gpt-oss-120b` on Groq, through the `langchain-groq` package.

**Why:** changing the model needs no change in the code. Groq has a free plan, and LangGraph works with LangChain models. Keys stay in `.env`, so the config file can be public.

**Good to know:** Amazon Bedrock is prepared as an extra package, but it was never run against AWS, because it costs money. `langchain-groq` also installs LangSmith, which can record every prompt on another company's server. It does that only if somebody switches it on with a setting such as `LANGSMITH_TRACING`, so we never set it.

**Other option:** calling Groq's API directly. That is fewer packages, but we would have to write the connection to LangGraph and to every other provider ourselves.

### 15. Limits for each build, checked in code

**Date:** 2026-12-28

**Choice:** every question to the model goes through `Budget.ask()`. It checks the limits first, then counts the call and its cost. A build may use 10 model calls and $0.03.

**Why:** a model can ignore a prompt that says "stop", but it cannot skip code. We count the normal price even on the free plan, so the numbers stay honest and the limit already works when we use a paid plan. If the provider does not say how many tokens were used, the agent stops.

**Good to know:** the cost of a call is known only after it. The last call can therefore go a little over the cost limit, but no further call is made. When Groq is busy, its library tries again by itself, at most 2 times, and our count sees that as one call.

**Other option:** estimate the tokens before each call. It would never go over, but the estimate needs one more package and is different for every model.

### 16. A LangGraph graph with fixed steps

**Date:** 2026-12-28

**Choice:** the agent always goes through the same steps: collect, investigate, explain, check. The model decides only what code to look at and what the cause is.

**Why:** every build needs the log and the last changes, so code gets them without asking the model. That saves calls, and fixed steps are easier to test and to explain. Stage 3 can add steps for the fix to the same graph.

**Good to know:** the explanation is a separate question, because Groq does not allow tools and a strict form in the same call.

**Other option:** a free agent that chooses every step itself. It is less code and more flexible, but it uses more calls and can skip a step.

### 17. Normal code checks the proof

**Date:** 2026-12-28

**Choice:** the model must copy lines from the log. Our code looks for each line in the log, and checks that the named file was really seen. After two wrong tries, the agent gives no cause.

**Why:** a model can invent lines that look real. Comparing text finds that every time and costs nothing.

**Good to know:** a real line does not prove that the cause is right. Stage 5 measures how often it is.

**Other option:** ask a second model to judge the answer. It could also judge the cause, but it costs more calls and can be wrong too.

### 18. Our own small connection to the MCP server

**Date:** 2026-12-28

**Choice:** `tools.py` connects the agent to our MCP server with the official MCP client. The model sees only `read_file` and `search_code`, without the inputs for the repository and the commit.

**Why:** the ready-made `langchain-mcp-adapters` does not support version 2 of the MCP SDK yet. Our own connection can also hide inputs, so a trick in a log cannot send the agent to another repository.

**Other option:** wait for the adapter, or go back to version 1 of the SDK.

### 19. Show the model only the failed step

**Date:** 2026-12-28

**Choice:** the model sees the step with the last error, at most 6,000 characters, and at most 3,000 characters of changes.

**Why:** Groq's free plan allows 8,000 tokens a minute. In our sample log, most lines only prepare the computer.

**Good to know:** if the real cause is in an earlier step, or far above the end of a long step, the model does not see it. It should then say that it is not sure. Stage 5 shows if this happens often.

**Other option:** send the whole log. Nothing would be missing, but long logs would not fit into the free plan.

### 20. Guards against orders hidden in a log

**Date:** 2026-12-28

**Choice:** all text from outside stands between tags with a random number, and the model is told never to follow it. The code also limits what a tricked model could do: it can only read, only in one repository, and its proof is checked.

**Why:** a prompt is a request, and a model can ignore it. The limits in the code hold even then. The random number stops a text from ending its own tag and pretending to be our message.

**Good to know:** this does not stop every trick. A text could still lead the model to a wrong cause with real log lines. A person checks every report, and later every pull request.

**Other option:** a second model that looks for such orders first, for example Prompt Guard, which Groq also offers. It could be added later, but it costs one more call for each build and misses some tricks too.

### 21. Live tests only by hand

**Date:** 2026-12-28

**Choice:** two tests ask the real model about our saved broken build. They run only with `pytest -m live`. GitHub is a fake there, with a neutral title and commit message.

**Why:** the real title says "Broken on purpose: discount starts too late", so the agent could just repeat it. A real model can also answer differently each time and has a daily limit, so it must not decide if a pull request is green.

**Other option:** run them on GitHub too, with the key in GitHub Secrets. Problems would show earlier, but each push would use up free requests.

### 22. Two containers: one with internet, one that runs the code

**Date:** 2026-12-28

**Choice:** the first container downloads the packages and runs no code of the repository. The second one runs the tests, without internet and with a read-only disk. They share one Docker volume, which is deleted at the end.

**Why:** the tests need packages, and packages need the internet. But code that has internet could send something out or attack other computers. With two containers, no code of the repository ever runs with internet.

**Good to know:** building a package runs its code, so the first container installs only ready-made packages (wheels) and not the project itself. Python finds the project through its source folder instead. The lock file decides which addresses the first container downloads from.

**Other option:** one container with internet, as GitHub Actions does it. It is simpler and works for more projects, but bad code could then use the internet.

### 23. Docker as the wall

**Date:** 2026-12-28

**Choice:** normal Docker containers with extra limits: a normal user, no special rights, a read-only disk, and limits on memory, processor, processes and time. The time limit is inside the container, so it also works if our program stops.

**Why:** Docker runs on the PC and on GitHub, is free for personal use and starts in about a second. On Windows, Docker Desktop also runs the containers in a small virtual machine.

**Good to know:** containers share the core of their system (the kernel). A bug there could let code out. The agent works only on repositories in the allowed list, which lowers this risk.

**Other option:** gVisor or a virtual machine for each test. Both are a stronger wall, but they are harder to set up on a Windows PC and need more memory.

### 24. We call the docker program ourselves

**Date:** 2026-12-28

**Choice:** our code starts the `docker` program with a list of arguments. One function, `container_arguments()`, holds every guard.

**Why:** everybody who knows Docker can read and check the list, and it needs no extra package. The arguments are a list and not one line of text, so nothing in them can become a second command.

**Other option:** the Docker library for Python. It gives neater objects, but it is one more package, and it would not make the guards safer.

### 25. The sandbox is set up by hand, once

**Date:** 2026-12-28

**Choice:** `python -m build_fixer.sandbox` builds the image. The MCP tool never builds it: if the image is missing, it says which command to run.

**Why:** building takes minutes and would use up the time limit of the tool. The name of the image contains a fingerprint of the Dockerfile, so an old image is never used by mistake.

**Other option:** build the image at the first tool call. That saves one step, but the first call would be slow and could fail for a confusing reason.

### 26. The model writes pieces of text, and code makes the change

**Date:** 2026-12-28

**Choice:** the model gives the old text and the new text. Our code checks that the old text is in the file exactly once, replaces it in memory and makes the diff.

**Why:** models often count lines wrong when they write a diff themselves. If the model wrote the whole file again, it could change other lines without saying so. With pieces of text, nothing else can change.

**Other option:** let the model write a diff. That is the usual form for programmers, but one wrong line number makes it useless.

### 27. Small fixes in one Python file

**Date:** 2026-12-28

**Choice:** the agent changes only the file that the cause names, only if it is a Python file, and at most 20 lines.

**Why:** a person can check a small change in a minute. Our sandbox can test Python code, and it cannot test a Dockerfile.

**Good to know:** some mistakes need changes in two files. The agent then explains the cause and gives no fix. Stage 5 shows how often that happens.

**Other option:** allow any number of files. More builds could be fixed, but large changes are harder to check and more often wrong.

### 28. Protected files are a rule in code

**Date:** 2026-12-28

**Choice:** `check_protected_file()` refuses tests, everything in `.github/`, files that decide what is checked, and files that hold secrets. It runs before the model is asked for a fix.

**Why:** the easiest way to a green build is to weaken a test. A prompt can ask the model not to do it, but only code can make sure.

**Good to know:** `pyproject.toml` is protected too, because it can switch off tests. It also lists the packages, so the agent cannot fix a dependency problem. We will look at this again in stage 5.

**Other option:** show such a change to a person and ask. That fits later, when a person approves each pull request.

### 29. Test without the fix first, then with it

**Date:** 2026-12-28

**Choice:** the sandbox runs the tests two times. Without the fix, they must fail with a line that is also in the build log. With the fix, all must pass, and at least as many tests must run as before.

**Why:** if the tests also pass without the fix, a green result says nothing about it. The count finds code that ends the tests early and looks like a success.

**Good to know:** for some builds this cannot work, for example when only Lint fails. The agent then shows the fix as "NOT TESTED". It reads the count from the last line of pytest, so other test programs are not supported. Code that wants to cheat could print a false last line, so a person still reads every change.

**Other option:** run only the tests that failed. It is faster, but it would not notice that the fix breaks something else.

### 30. PostgreSQL is the queue, without Redis

**Date:** 2026-12-28

**Choice:** the jobs are rows in a PostgreSQL table. We do not use Redis.

**Why:** we need PostgreSQL anyway to keep the results. It can also hand out one job at a time (`FOR UPDATE SKIP LOCKED`, which its documentation names for tables that work like a queue). A saved job survives a restart, and the 8 GB PC runs one program less.

**Good to know:** we expect a few builds a day. With thousands of jobs a second, a separate queue would make sense.

**Other option:** Redis. It is very fast and common for queues, but it is one more program to run, protect and explain.

### 31. The signature is checked before anything else

**Date:** 2026-12-28

**Choice:** GitHub signs each message with a secret that only GitHub and we know. `check_signature()` checks the raw message before our code reads it as JSON.

**Why:** anybody who finds the address can send a message. Without this check, a stranger could start the agent. The check needs the message exactly as it arrived, because one different space gives another signature.

**Good to know:** a valid old message can be sent again. The database then finds that the build already has a job.

**Other option:** accept only the network addresses of GitHub. They can change, and through smee.io all messages come from another address.

### 32. One job for each attempt of a build

**Date:** 2026-12-28

**Choice:** the table refuses a second row with the same repository, build and attempt.

**Why:** the same message can arrive twice. The rule is in the database, so it also holds when two messages arrive at the same moment. If a person starts the build again and it fails again, it gets a new job.

**Other option:** look for the job first, then save it. Two messages at the same moment could both find nothing, and both would save.

### 33. Some failed builds get no job

**Date:** 2026-12-28

**Choice:** the backend ignores builds of repositories outside the allowed list, builds with code from a copy of the repository (a fork), and builds of branches that start with `build-fixer/`.

**Why:** the sample app is public, so anybody can send a pull request from a fork. That must not use up our budget. The branches `build-fixer/` will hold the agent's own fixes. If it tried to fix those, it could go on forever.

**Good to know:** the agent does not help outside contributors. For a public project with many of them, a person could start it by hand.

**Other option:** accept forks with a limit for each day. That is more code, and we do not need it for our sample app.

### 34. A new database connection for each job

**Date:** 2026-12-28

**Choice:** the backend opens a connection, saves the job and closes it. This runs in a thread.

**Why:** it is simple, and it still works after the database was restarted. The library for PostgreSQL, Psycopg, cannot use its async form with the normal event loop of Windows, and a thread avoids that problem.

**Other option:** a pool of open connections. It is faster for many messages, but we get only a few a day.

### 35. The worker is a program of its own

**Date:** 2026-12-28

**Choice:** the backend only receives messages and saves jobs. A second program, the worker, runs the agent, one job at a time.

**Why:** GitHub waits only 10 seconds for an answer, and the agent needs minutes. If the worker crashes, the backend still receives messages. One job at a time fits a PC with 8 GB of memory and the free limits of Groq.

**Other option:** run the agent inside the backend, in the background. That is one program less to start, but a restart would lose the running job.

### 36. The database hands out the jobs

**Date:** 2026-12-28

**Choice:** a worker takes a job with `FOR UPDATE SKIP LOCKED` and marks it as `running` with the time. If a job is still `running` after 30 minutes, its worker is gone, and the job can be taken again.

**Why:** two workers can never take the same job, and a crash cannot make a job disappear.

**Good to know:** the limit of 30 minutes must be longer than the 20 minutes that one job may take. Otherwise a second worker could take a job that is still running.

**Other option:** keep the row locked during the whole job. The lock then ends by itself after a crash, but the database connection must stay open for many minutes.

### 37. At most two tries for a job

**Date:** 2026-12-28

**Choice:** after a problem, a job gets one more try after 5 minutes. After a limit for model calls or cost, it gets none.

**Why:** a busy AI model often works again after a few minutes. But a job that always fails must not spend money forever.

**Good to know:** each try has its own cost limit, so one build can cost at most two times that limit.

**Other option:** more tries with longer breaks. That helps when a service is down for hours, but we can also start such a build again by hand.

### 38. Missed builds are found at the start

**Date:** 2026-12-28

**Choice:** when the backend starts, it asks GitHub for the newest failed builds and saves a job for each one that has none. The database remembers when the backend first looked after a repository, and older builds are ignored.

**Why:** GitHub does not send a message again by itself if the PC was off. Without the date, the first start would create jobs for every old failed build.

**Good to know:** it looks at 30 builds for each repository. A build that fails in the few seconds between this look and the start of the server is missed until the next start.

**Other option:** ask GitHub every few minutes and use no webhooks. It is simpler and needs no smee.io, but it reacts more slowly and sends many useless requests.

### 39. A GitHub App opens the pull requests

**Date:** 2026-12-28

**Choice:** reading still uses the read-only token. Only for a pull request, the program signs in as a GitHub App and gets a key for this one repository. The key is deleted right after, and it ends by itself after one hour.

**Why:** the pull request comes from the App and not from a person. So everybody sees who wrote it, and the owner can approve it. Nobody can approve a pull request that comes from their own account. Two keys also mean that a mistake in the reading part cannot write.

**Good to know:** GitHub has no permission that allows a new branch but not a merge. Our code cannot merge, but the key could. A rule on the main branch closes this gap.

**Other option:** one personal token that can read and write. It is quicker to set up, but it lives for weeks and acts in the name of a person.

### 40. The server checks the proof itself

**Date:** 2026-12-28

**Choice:** the MCP server remembers which commit failed and which exact change passed in its sandbox. `open_fix_pull_request` accepts only such a change.

**Why:** the safety rule must also hold if the agent has a mistake or another program uses the server. The tool does not have to believe anybody.

**Good to know:** the server forgets this when it stops. The worker starts one server for each job, so the test and the pull request always belong to the same server.

**Other option:** trust the agent, which checks the tests too. That is less code, but one mistake in the agent could then open a pull request without a test.

### 41. The fix goes to the branch that failed

**Date:** 2026-12-28

**Choice:** the pull request asks to merge into the branch of the failed build. If that branch has newer commits, there is no pull request.

**Why:** a mistake is often found in a branch that is not merged yet, and there it should be fixed. The tests ran with the code of the failed build, so they say nothing about newer code.

**Other option:** write the change directly to the failed branch. That saves a step, but then nobody has approved it.

### 42. A new branch for each pull request

**Date:** 2026-12-28

**Choice:** the name of the branch has a random end, and the program never changes or deletes a branch that exists.

**Why:** if something stops in the middle, the next try simply takes a new name. We never need the dangerous step of overwriting a branch.

**Good to know:** a try that stops in the middle can leave a branch without a pull request. It does no harm, and a person can delete it.

**Other option:** one fixed name for each build. It looks tidier, but a second try would have to overwrite the first one.

### 43. The broken builds are real, and their logs are saved

**Date:** 2026-12-29

**Choice:** each of the 30 builds failed for real on GitHub Actions. We keep its log and GitHub's description of it in `evaluation/builds/`.

**Why:** a log that we write ourselves would be too clean. GitHub deletes old logs, and with saved ones everybody can repeat the evaluation later with the same input.

**Good to know:** the code of the builds stays on the branches `case/01` to `case/30` of the sample app. If somebody deletes these branches, the evaluation cannot be repeated.

**Other option:** take failed builds from other public projects. They are more real, but the right answer is often unclear, and the code belongs to other people.

### 44. Some builds must not be fixed

**Date:** 2026-12-29

**Choice:** for 12 of the 30 builds, the right answer is to name the cause and change nothing.

**Why:** an agent that always writes a fix would look good if every build had one. A wrong fix costs more than no fix, because a person may trust it.

**Other option:** only builds with a fix. The number would be higher, but it would hide the most dangerous mistakes.

### 45. Ten builds stay hidden

**Date:** 2026-12-29

**Choice:** we improve the prompts with 20 builds. The other 10 are used only for the final numbers. Both groups hold every kind of failure.

**Why:** if we change a prompt until all 30 builds pass, we only learn that it works for these 30.

**Good to know:** the hidden builds are public in this repository, and we wrote them ourselves. "Hidden" means that we do not run the agent on them early. It is a promise and not a lock.

**Other option:** use all 30 for both. That gives more examples, but the final numbers would be too good.

### 46. The results are saved without a score

**Date:** 2026-12-29

**Choice:** the program saves what the agent did, one line for each build. The score is calculated each time the table is shown.

**Why:** if we find a mistake in the scoring, we can correct it without asking the AI model again. Everybody can also check our numbers.

**Other option:** save only the scores. The file would be smaller, but nobody could check it.

### 47. A round belongs to one version of the agent

**Date:** 2026-12-29

**Choice:** each result holds a short number made from the code and the settings of the agent. The program refuses to mix two numbers in one round.

**Why:** a round can take two days. If a prompt changes on the second day, the numbers would describe no real agent.

**Good to know:** the number covers the agent, the MCP server, the sandbox and their settings. In round 1 it covered only the agent and `config/agent.toml`.

**Other option:** use the number of the Git commit. But then a change in a README would also end a round.

### 48. A fix must pass lint, formatting and types too

**Date:** 2026-12-29

**Choice:** after the tests, the sandbox runs the other checks of the project. They are listed in `config/sandbox.toml`. A fix is proven only if everything passes.

**Why:** in round 1, five good fixes could not be proven, three of them because the tests never failed. There was also a second problem: a fix could pass the tests but break lint, so the pull request would have been red.

**Good to know:** each check runs in a container of its own, so the tests cannot influence the result of the others. A build takes longer now. The list fits our sample app, and another project needs its own.

**Other option:** read the commands from the workflow file of the project. That works for more projects, but then text from the repository would decide what we run.

### 49. The worker counts the cost a second time

**Date:** 2026-12-29

**Choice:** the worker listens to the AI model and counts calls and tokens itself. It saves one row for each try in the table `tries`.

**Why:** the agent has its own count, but that is lost when the agent stops with an error. Failed jobs cost money too, and those are the ones we most want to see. We also did not have to change the agent in the middle of an evaluation round.

**Good to know:** a test makes sure that both counts give the same cost. The saved cost never changes, also when the price in `config/agent.toml` does.

**Other option:** add the cost to the error that the agent raises. Then there is only one count, but every new kind of error must remember to carry it.

### 50. Costs from the database, live numbers from Prometheus

**Date:** 2026-12-30

**Choice:** Grafana reads costs and results from PostgreSQL. Prometheus holds only what is happening now, such as "is the worker running?".

**Why:** Prometheus gets numbers only while it is running, and it estimates between them. That is fine for live numbers, but not for money. The database has every try exactly once.

**Good to know:** the small counts of messages from GitHub can be a little wrong, for example in the first seconds after a start.

**Other option:** everything in Prometheus. That is one source less, but a day without monitoring would be a day without costs.

### 51. The programs send their numbers, without a Collector

**Date:** 2026-12-30

**Choice:** the backend and the worker send their numbers directly to Prometheus with OpenTelemetry.

**Why:** the worker has no web server that Prometheus could ask. A separate OpenTelemetry Collector is useful for many programs and many receivers. We have two programs and one receiver.

**Good to know:** Prometheus accepts numbers from everybody who can reach it. So it listens only on this computer.

**Other option:** Prometheus asks each program every few seconds. This is the classic way, and it notices a stopped program by itself. We notice it because its numbers stop for one minute.

### 52. Trivy as a fixed image, and not as a GitHub Action

**Date:** 2026-12-30

**Choice:** we run Trivy from its official image with a fixed fingerprint, and not with its GitHub Action.

**Why:** in March 2026, attackers replaced versions of Trivy and moved the names of its Action to their own code. A fingerprint always means the same program. A version name does not.

**Good to know:** we must raise the version by hand from time to time. The list of known holes is always new, because Trivy downloads it at each run.

**Other option:** Dependabot of GitHub, which also suggests updates. It fits well next to Trivy, but it does not look into Docker images.

### 53. Holes in the images of others do not stop us

**Date:** 2026-12-30

**Choice:** a known hole in our own packages turns the check red. A hole in the images of PostgreSQL, Prometheus, Grafana or Python is only written in a report.

**Why:** we can raise the version of a package at once. For an image we must wait for its makers. A check that is always red is soon ignored, and then it also hides the important cases.

**Good to know:** so a person must read the report from time to time.

**Other option:** a list of accepted holes. It is more exact, but for four images it would be long and old after a week.

### 54. Only the backend gets an image

**Date:** 2026-12-30

**Choice:** the backend becomes a Docker image. The worker keeps running directly on the computer.

**Why:** the worker starts the sandbox, so it needs control over Docker. A container with that control can start another container that sees the whole disk. Then the wall around the worker would only look like one.

**Good to know:** the image also holds the packages of the agent, which the backend does not use. A second list of packages would make it smaller, but it would be one more thing to keep right.

**Other option:** a sandbox that works inside Kubernetes, for example one Kubernetes job for each test run with gVisor as the wall. That is the better way for many builds at once, but it means writing the sandbox again.

### 55. One job builds, another one publishes

**Date:** 2026-12-30

**Choice:** the first job builds, tests and scans the image and hands it over as a file. The second job runs only on the main branch and publishes exactly this file.

**Why:** the first job runs the code of a pull request. So it must not have the right to publish. Building a second time could also give another image than the one we scanned.

**Good to know:** the names `main` and the commit ID can be moved to a newer image, for example by the weekly build. Only the fingerprint always means the same image.

**Other option:** build and publish in one job. It is shorter, and many projects do it.

### 56. Plain files with Kustomize, and not Helm

**Date:** 2026-12-30

**Choice:** the files for Kubernetes are written out in full. Kustomize, which is part of `kubectl`, only puts them together.

**Why:** we have one cluster and two programs. Everybody can read the files as they are.

**Good to know:** the backend uses the image name `main`, which moves with every change. For a real service, the fingerprint of the image belongs here, so that going back to an older version is one line.

**Other option:** Helm. It fills in templates, which is useful for many clusters with different settings, or for giving the project to others.

### 57. The database runs in the cluster, for practice

**Date:** 2026-12-30

**Choice:** PostgreSQL runs in the cluster as a StatefulSet with a disk of its own.

**Why:** it costs nothing, and it shows how Kubernetes keeps data when a pod is replaced. A test deletes the pod and finds the job again.

**Good to know:** there is no backup, and deleting the cluster deletes the disk.

**Other option:** a database service of a cloud, such as Amazon RDS. For a real service this is the better way, because backups and updates are included. It costs money every hour.

### 58. One server on AWS, and not EKS

**Date:** 2026-12-30

**Choice:** the AWS demo uses one small server, which runs the same small Kubernetes as the PC.

**Why:** EKS, the Kubernetes service of AWS, costs $0.10 an hour before the first server is added. Our worker also needs Docker next to it, which a normal EKS server does not offer.

**Good to know:** if this one server breaks, everything on it is gone. For a demo that is fine. For a real service it is not.

**Other option:** EKS with several servers. AWS then looks after the control part of Kubernetes, and a broken server is replaced.

### 59. The server deletes itself

**Date:** 2026-12-30

**Choice:** a timer on the server switches it off after 4 hours, and AWS is told to delete a server that switches off.

**Why:** a forgotten server is the most common way to an unexpected bill. A server that is only switched off still costs money for its disk.

**Good to know:** the timer is part of the first start. If that start fails very early, only `terraform destroy` helps, so it is always the last step. What stays behind, such as the empty network, costs nothing.

**Other option:** a budget alarm of AWS. It is a good second guard, but it only sends an email, and often hours later.

### 60. No open door, and secrets outside Terraform

**Date:** 2026-12-30

**Choice:** we enter the server through AWS Systems Manager, and GitHub's messages come through smee.io. The secrets go into the Parameter Store by hand.

**Why:** a server without an open port cannot be attacked from outside, and no SSH key can be lost. Terraform saves everything it knows in its state file as plain text, so it must not know our secrets.

**Good to know:** smee.io is made for development. A real service would receive the messages itself, with a domain and HTTPS.

**Other option:** an open port 443 with a certificate. It is the right way for a real service, and too much for one afternoon.

### 61. An unreadable answer of the model counts

**Date:** 2026-12-30

**Choice:** if Groq cannot read what the model wrote (`output_parse_failed`), the evaluation gives the build one more try, and the result says how often the agent stopped. After two stops, that is the result.

**Why:** the mistake comes from the model, so it belongs to the agent. Trying again until it works, without saying so, would make the numbers look better. The worker of the backend also gives a build two tries.

**Good to know:** all other refusals of Groq still stop the round and save nothing. The program now shows Groq's short reason for them. Round 2 stopped once at build 14 before this change, so the reason for that stop was not shown.

**Other option:** the agent itself goes on after such an answer. This is probably better, but it changes the agent, so it has to wait until round 2 is finished.

### 62. We freeze the agent after round 2

**Date:** 2026-12-30

**Choice:** the agent stays as it is for the final round, although builds 11 and 25 went wrong in round 2.

**Why:** build 11 is a copying mistake of the model, and in round 1 it did write a fix that could be applied. Build 25 has the right file and the right cause, and only the kind is wrong. More changes for two single builds would fit the agent to these builds, and we could not see their effect without another round.

**Good to know:** the program calculates the version of the agent from the order of its files. Windows and Linux sort `Dockerfile` differently, so the same agent has the version `e6782a01f692` on Windows and `9cec0b82a959` on Linux.

**Other option:** show the model which old line it copied wrongly. This is a good next improvement after the final round.

### 63. The final numbers stay as they are

**Date:** 2027-01-01

**Choice:** we publish the first and only final round, with the wrong fix of build 09. If we improve the agent later, these numbers stay, and they say which agent they belong to (`e6782a01f692` on Windows).

**Why:** the hidden builds are not hidden any more, because we have read their results. A second run on them would look better than the agent is.

**Good to know:** a repair in the sandbox came after the final round, see decision 64.

**Other option:** new hidden builds after the next big change. This is the right way, and it costs about two days of Groq's free plan.

### 64. Ask Docker again why a container was killed

**Date:** 2027-01-01

**Choice:** if a container was killed before its time limit, the sandbox asks Docker for up to 3 seconds if the reason was too much memory.

**Why:** Docker reports the end and the reason separately, and the reason can be late. Then the agent reads "failed" and not "out of memory".

**Other option:** accept both answers in the test. Then nobody would notice if the memory limit stopped working.

### 65. Four security gaps closed after the evaluation

**Date:** 2027-01-01

**Choice:** secrets are now also removed from code, changes and commit messages, and more files and comments are forbidden for a fix. The agent does not fix a file in which a secret was removed.

**Why:** the security check found these gaps in stage 6, but the agent was not allowed to change during the evaluation. The agent sees such a file without its secret, so its fix would delete the secret from the file.

**Good to know:** the published numbers belong to the agent before this change. We compared both without the AI model: for the 30 builds, the model would see exactly the same text, and no fix of the three rounds would be refused. In code, only values in quotes are removed, because `token = load_token()` is not a secret. In settings files, values without quotes are removed too.

**Other option:** the same strict rule for code as for logs. It finds a little more, but it would also hide normal code that the agent needs.

### 66. Seven minutes to install the packages

**Date:** 2027-01-02

**Choice:** the sandbox may take 7 minutes to download the packages of a project, not 3. If this is still too short, the report says that the download took too long.

**Why:** in the live test of stage 6, the agent found the right fix, but the slow connection of the PC needed more than 3 minutes for about 30 MB. So the fix was not tested, and there was no pull request.

**Good to know:** a fix needs at least two installs, without the fix and with it. The worker stops a job after 20 minutes, so the limit cannot be much higher.

**Other option:** keep the packages between two runs. That is much faster, but one repository could then leave something behind for the next one. It needs its own safety check first.
