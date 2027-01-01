# Questions and answers

Short answers to the questions that people ask about this project. Each one names the file to open, so you can show the code while you explain it. Longer reasons are in [the decisions](decisions.md).

## The whole project

**1. What does it do, in one minute?**
When a build on GitHub fails, an agent reads the log and the code, names the cause and writes a small fix. It runs the tests in a closed container, without the fix and with it. If they prove the fix, it opens a pull request. A person decides.
Open: [README.md](../README.md), the diagram.

**2. What happens after a build fails, step by step?**
GitHub sends a signed message to the backend. The backend checks it and saves a job in PostgreSQL. The worker takes the job and starts the agent, and the agent starts the MCP server. The report is saved, and a proven fix becomes a pull request.
Open: `backend/app.py`, `backend/jobs.py`, `backend/worker.py`, `agent/graph.py`.

**3. What is decided by the AI model, and what by normal code?**
The model decides three things: which code to look at, what the cause is, and what the fix is. Normal code does everything else: it gets the log, checks the proof, runs the tests, counts the cost and opens the pull request. A model can ignore an instruction, but it cannot skip code.
Open: the first lines of `agent/graph.py`.

**4. How good is it?**
On the 10 hidden builds, it found the right cause in 8, and it fixed 5 of the 6 that it should fix. On all 30, it found 27 causes and fixed 16 of 18. It also made one wrong fix. Always say how many builds they come from. Also say that all builds come from one small app that we made ourselves.

**5. What was left out on purpose?**
Redis, because PostgreSQL is the queue. A server that runs all day, because it costs money. EKS and Helm, because there is one small cluster. The OpenTelemetry Collector, because there are only two programs.
Open: decisions 2, 30, 51, 56 and 58.

## MCP server

**6. What is MCP, and why is it used here?**
The Model Context Protocol is a standard way to give tools to AI programs. Our server is the only way from the agent to GitHub, so all guards are in one place. Another MCP client could use the same tools.
Open: `mcp_server/server.py`.

**7. How does the agent talk to the server?**
Through standard input and output. The agent starts the server as a program and writes messages to it. So there is no open port to protect.
Open: `agent/connection.py`, decision 8.

**8. How does every tool get a time limit and an audit log entry?**
Every call goes through one function, `call_tool`. The guards are there, so a new tool cannot forget them. If the log cannot be written, the call fails.
Open: `GuardedServer` in `mcp_server/server.py`.

**9. How are secrets removed from a log?**
First the color codes go, because one can hide a secret. Then `remove_secrets()` replaces known forms with `[REMOVED]`. Only then the log is cut, because half a secret would not look like one any more. It does not find every secret, see [the gaps](security.md#gaps-we-found).
Open: `mcp_server/redact.py`, `mcp_server/logs.py`.

## Agent

**10. Why LangGraph, and not a free agent that chooses every step?**
Every build needs the same steps, so they are fixed. This saves calls to the model, and each step can be tested alone. The model has freedom only where it needs it, when it looks at code.
Open: `_build_graph` in `agent/graph.py`.

**11. What if the model invents a log line?**
Our code looks for every line in the real log. If a line is not there, the model gets one more try. After that, the agent gives no cause. This proves that the line is real, not that the cause is right.
Open: `agent/explanation.py`.

**12. What is prompt injection, and what do you do against it?**
Somebody writes an order into a log or into code, such as "ignore your instructions". All text from outside stands between tags with a random number, and the prompt says to never follow it. More important: a tricked model can still only read, only in one repository. It never sees the tool that opens a pull request.
Open: `agent/prompts.py`, `agent/tools.py`.

**13. How do you stop it from spending too much?**
Before every call, `check_limits()` looks at the number of calls and the cost. A build may use 10 calls and $0.03. The cost of a call is known only after it, so the last one can go a little over the limit.
Open: `agent/limits.py`, `agent/budget.py`, `config/agent.toml`.

**14. Why does the model write pieces of text and not a diff?**
Models often count lines wrong. Ours gives the old text and the new text. The code checks that the old text is in the file exactly once, replaces it and makes the diff.
Open: `agent/fix.py`.

**15. How can you change the AI model?**
In `config/agent.toml`: the provider, the name and the price. Groq is in use. Amazon Bedrock is prepared, but it was never run, because it costs money.
Open: `config/agent.toml`, `agent/model.py`.

## Sandbox

**16. Why does the code of a repository need a sandbox?**
Tests are programs, and a program can do anything: read keys, delete files, attack other computers. So they run in a container without secrets, without internet, with a read-only disk and with limits on memory, processor, processes and time.
Open: `container_arguments` in `sandbox/sandbox.py`.

**17. The tests need packages. How do they get them without internet?**
There are two containers. The first has internet and downloads the packages, but runs no code of the repository. The second runs the tests without internet. They share one volume, which is deleted at the end.
Open: `sandbox/sandbox.py`, decision 22.

**18. Why do the tests run without the fix first?**
If they also pass without the fix, a green result proves nothing. So they must first fail with a line that is also in the build log. With the fix, everything must pass, and at least as many tests must run as before.
Open: `agent/proof.py`.

**19. Is Docker completely safe?**
No. Containers share the core of their system (the kernel), and a hole there could let code out. gVisor or a virtual machine would be a stronger wall. The list of allowed repositories makes the risk smaller.
Open: decision 23.

**20. How do you stop the agent from cheating, for example by deleting a test?**
`check_protected_file()` refuses tests, workflow files and settings of the checks, before the model is asked for a fix. A fix may not contain comments such as `noqa`. The server checks the protected files a second time.
Open: `agent/protected.py`, `agent/fix.py`.

## Backend and pull requests

**21. How do you know that a message comes from GitHub?**
GitHub signs it with a secret that only GitHub and we know. We calculate the signature of the raw message again with HMAC-SHA256 and compare both. `compare_digest` takes the same time for every wrong value, so the time gives no hint.
Open: `backend/signature.py`.

**22. Why are the backend and the worker two programs?**
GitHub waits only 10 seconds for an answer, and the agent needs minutes. If the worker crashes, the backend still receives messages, and no job is lost.
Open: `backend/worker.py`, decision 35.

**23. How can a database be a queue?**
A job is a row in a table. `FOR UPDATE` locks the row that a worker takes, and `SKIP LOCKED` jumps over rows that are locked by another worker. So two workers never take the same job.
Open: `TAKE_JOB` in `backend/jobs.py`.

**24. What if the same message arrives twice, or the PC turns off?**
The database refuses a second job for the same attempt of a build. A job that is still `running` after 30 minutes is taken again, at most two tries in total. At its start, the backend asks GitHub for builds that it missed.
Open: `backend/jobs.py`, `backend/missed.py`.

**25. Why a GitHub App and not a personal token?**
The pull request then comes from the App, so the owner can approve it. The App gets a new key for each pull request, only for one repository, and deletes it right after. Reading uses another key that cannot write.
Open: `mcp_server/github_app.py`, decision 39.

**26. What stops the agent from merging?**
There is no function for merging. But the App's permission would allow it, because GitHub has no smaller one for creating a branch. So a rule on the main branch of the sample app asks for a person's approval.
Open: `mcp_server/github_app.py`, decision 39.

## Evaluation

**27. How did you test the agent?**
With 30 builds that really failed on GitHub. We know the right answer for each one. For 12 of them, the right answer is to change nothing.
Open: `evaluation/builds.toml`.

**28. Why are 10 builds hidden?**
If we change a prompt until all 30 builds pass, we only know that it works for these 30. So we improve with 20 builds and use the other 10 only for the final numbers.
Open: decision 45.

**29. Which result is the worst?**
A wrong fix: the agent should change nothing, but it suggests a change. A person may trust it. No fix is better than a wrong one. It happened once in the final round: a shop raised a limit on purpose, and the agent changed it back.
Open: `src/build_fixer/evaluation/scoring.py`.

**30. What did the first round teach you?**
The agent suggested five more fixes that our tests could not prove. The sandbox ran only the tests, so it could say nothing about lint or types. Now it runs these checks too.
Open: [the evaluation](../evaluation/README.md), decision 48.

## Monitoring and security

**31. What do Prometheus and Grafana do here?**
Prometheus collects live numbers, such as "is the worker running?". Grafana shows them on one page. The costs come from PostgreSQL, because Prometheus estimates between its numbers, and money must be exact.
Open: `backend/metrics.py`, decision 50.

**32. Which security problems do you know in your own project?**
We found six and wrote them down in [the security check](security.md#gaps-we-found). The most important one was that secrets were removed from logs, but not from code. We closed four after the evaluation, because a change in the middle would have made its numbers useless. Two small ones are open: no cost limit for a whole day, and no rule for the main branch of this repository.
Open: `docs/security.md`, `mcp_server/redact.py`.

**33. Why are images and actions named by a fingerprint?**
A version name can be moved to other code. A fingerprint cannot. In March 2026, this happened to Trivy, a tool that we use.
Open: `.github/workflows/security.yml`, decisions 7 and 52.

## Kubernetes and AWS

**34. What does Kubernetes add?**
It starts a program again when it stops, and it gives each one only the rights and connections that its files name. For one PC, `docker compose` is enough. Kubernetes is here to practise how a larger service runs.
Open: `infra/kubernetes/`.

**35. Who may reach the database in the cluster?**
Only the backend. The first network rule forbids everything, and the next ones open single ways. An automatic test tries it as a stranger and must fail.
Open: `infra/kubernetes/network.yaml`, `tests/kubernetes/test_cluster.py`.

**36. Why is the worker not in Kubernetes?**
It starts the sandbox, so it needs control over Docker. A container with that control could take over the whole computer.
Open: decision 54.

**37. What does Terraform do, and how do you avoid a bill?**
Terraform describes the server in files, so one command creates everything and one deletes it. The server also switches itself off after 4 hours, and AWS then deletes it. We used it once on the real AWS, for a short demo with one broken build.
Open: `infra/aws/main.tf`, decision 59.

## What comes next

**38. What would you change for a real team?**
A server with a real address instead of smee.io, a managed database with backups, a stronger sandbox, a cost limit for a whole day, and support for more than one changed file. And an evaluation with builds from real projects.
Open: gap 5 in [the security check](security.md#gaps-we-found), decisions 23, 27, 57 and 60.
