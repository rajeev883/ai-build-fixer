# Pull requests

The worker opens a pull request if the agent has a fix and the tests have proven it. The command `python -m build_fixer.agent` never does. The AI model does not know the tool: only normal code can call it.

The pull request asks to merge a new branch, `build-fixer/run-...`, into the branch that failed. It shows the cause, the log lines, the fix and both test results. **A person reviews and merges it.**

| Guard | What it does | Code |
| --- | --- | --- |
| Proof | The MCP server remembers what its own sandbox has shown. The tests of this commit must fail without the change and pass with exactly this change | `server.py` |
| No merge | The program has no function for merging and none that changes an existing branch | `github_app.py` |
| Protected files | Checked a second time, also here | `server.py` |
| Same code | Refused if the branch has newer commits than the failed build, or if the build is not a failed one any more | `server.py` |
| One for each build | A build that already has a pull request does not get another one, also after it was closed | `github_app.py` |
| Small, short-lived key | A new key for each pull request. It works for one repository, only for contents and pull requests, and is deleted right after | `github_app.py` |
| Workflow files | The App has no permission for them, so GitHub itself refuses such a change | GitHub |
| Marked text | Text from the model and the log stands inside code marks, so it cannot add links, pictures or messages to people | `pull_request.py` |

**Good to know:** the permission to write contents would also allow merging. GitHub has no smaller one for creating a branch. So the main branch of the repository also needs a rule that asks for the approval of a person.

Without the GitHub App, everything else still works, and the report says why there is no pull request.
