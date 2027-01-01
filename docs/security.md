# Security check

Done on 2026-12-30, for stage 6. It has three parts: the safety rules with their proof, the gaps we found, and the search for known holes.

**What this is not:** nobody from outside has checked the project. The person who builds it and an AI wrote this page together. A test (`tests/test_security_page.py`) makes sure that every file and test named here exists, but only reading them shows that they are good.

## The safety rules and their proof

| Rule | Where the code makes sure | Tests that prove it | What it cannot do |
| --- | --- | --- | --- |
| Never merge, never push to main | `src/build_fixer/mcp_server/github_app.py` has no function for it, and every fix gets a new branch | `test_opens_a_pull_request_on_a_new_branch` | GitHub's permission would allow a merge. The rule "Protect main" of the sample app closes this gap |
| Only allowed repositories, smallest permissions | `src/build_fixer/mcp_server/allowed.py`, `src/build_fixer/mcp_server/github_app.py` | `test_refuses_other_repositories_without_asking_github`, `test_other_repositories_never_reach_the_sandbox`, `test_reads_with_one_key_and_writes_with_another` | The permissions of the token and the App are chosen by hand on GitHub |
| Text from outside is data, never an order | `src/build_fixer/agent/prompts.py`, `src/build_fixer/agent/tools.py` | `test_a_text_cannot_leave_its_tag`, `test_a_model_that_follows_the_orders_cannot_do_harm`, `test_the_model_never_sees_the_tool` | A clever text can still lead the model to a wrong cause |
| Closed sandbox with limits | `src/build_fixer/sandbox/sandbox.py` | `test_the_tests_have_no_internet`, `test_our_settings_do_not_reach_the_container`, `test_a_test_that_uses_too_much_memory_is_stopped`, `test_a_test_cannot_start_endless_processes`, `test_a_test_that_never_ends_is_stopped` | Containers share the core of their system. A hole there could let code out |
| Remove secrets from logs and code before the model | `src/build_fixer/mcp_server/redact.py`, `src/build_fixer/mcp_server/logs.py` | `test_removes_every_secret_in_a_text`, `test_finds_a_secret_with_a_color_code_inside`, `test_nothing_is_shown_if_removing_secrets_fails` | It finds only known forms and telling names |
| Never pass by weakening tests | `src/build_fixer/agent/protected.py`, `src/build_fixer/agent/fix.py`, `src/build_fixer/agent/proof.py` | `test_1_refuses_files_in_a_protected_folder`, `test_refuses_a_bad_fix`, `test_accepts_a_fix_only_when_all_tests_ran_and_passed` | Code that only works for the values in the tests can pass too, so a person must read the fix |
| Never edit workflows or security settings | `src/build_fixer/agent/protected.py`, checked again in `src/build_fixer/mcp_server/server.py` | `test_3_refuses_protected_settings`, `test_refuses_protected_files_before_asking_github` | The App also has no permission for workflow files. That is a setting on GitHub |
| Stop at a set number of tries and a set cost | `src/build_fixer/agent/limits.py`, `src/build_fixer/agent/budget.py`, `src/build_fixer/backend/jobs.py` | `test_does_not_ask_the_model_after_a_limit`, `test_the_limit_stops_the_agent`, `test_a_failed_job_waits_and_gets_one_more_try` | The last call can go a little over the limit. There is no limit for a whole day, see gap 5 |

Also checked: only messages with GitHub's signature are read (`test_refuses_a_missing_signature_before_reading_the_message`), Grafana cannot read reports or change anything (`test_the_user_of_grafana_can_only_read_numbers`), and the log of all tool calls cannot be faked by an input (`test_arguments_cannot_fake_an_entry_or_fill_the_log`).

## Gaps we found

The check found six gaps. Four of them waited for the end of the evaluation, because it measures one version of the agent. They were closed on 2027-01-01.

| # | Gap | How bad | State |
| --- | --- | --- | --- |
| 1 | Secrets are removed from logs, but not from code, changes and commit messages. A password written into the code would reach the AI model | Medium | **Closed.** They are removed there too: `test_removes_secrets_from_a_file`, `test_the_search_does_not_tell_a_secret`, `test_removes_secrets_from_changes_and_messages`. The agent does not fix a file that holds a secret: `test_a_file_with_a_secret_is_not_fixed` |
| 2 | Keys of Groq, OpenAI, Google, Slack and GitLab are found only with a telling name in front, such as `token=` | Medium | **Closed:** `test_7_removes_keys_of_other_services_without_a_name`. Other services can have forms that we do not know |
| 3 | A fix may add `# flake8: noqa`, which switches lint off for a whole file, or `# fmt: off` | Medium | **Closed:** `test_refuses_a_bad_fix` |
| 4 | `tests.py`, `test.py`, `setup.py` and `noxfile.py` are not protected if they are outside a test folder | Low | **Closed:** `test_8_refuses_more_files_that_decide_what_is_tested` |
| 5 | There is a limit for each build, but not for a whole day. Many failed builds could cost much on a paid plan. The free plan of Groq charges nothing | Low | Open. Before anybody uses a paid model |
| 6 | The main branch of this repository has no rule that asks for a pull request. The agent cannot reach this repository, but a person could push by mistake | Low | Open. A setting on GitHub |

**Do the published numbers still count?** They belong to the agent before this change, see decision 65. We compared old and new without the AI model: for all 30 builds, the code, the last changes and the logs that the model can see are exactly the same, and the new rules refuse none of the fixes of the three rounds.

Secrets in code are found by their form or by the name in front of them. A password in a variable with a harmless name is not found. So do not give the agent a repository that holds real secrets.

## Known holes in the programs we use

[Trivy](https://trivy.dev) compares our packages and images with a list of known holes. It runs on every pull request and every Monday, see `.github/workflows/security.yml`.

| What | Result on 2026-12-30 | What happens with a new hole |
| --- | --- | --- |
| Our Python packages | None | The check turns red if a newer version closes it |
| Our Dockerfile | One small hint: no health check. The sandbox does not need one | The check turns red for a serious mistake |
| Our image of the backend | None that a newer version closes. The first scan found five in `pip`, so `pip` is not in the image any more | The check turns red, and the image is not published |
| Images of others: Python, PostgreSQL, Prometheus, Grafana | Many. For example, PostgreSQL has one critical hole, in a small start program | Only a report. We cannot repair them, but we can take a newer version |

The images of others are the weakest point of this list. Two things make it smaller: PostgreSQL, Prometheus and Grafana can be reached only from this computer, and the sandbox has no internet while foreign code runs. The check already helped once: we took Grafana 13.4.1 instead of 13.4.0, because its main program had six serious holes less.

A scanner knows only holes that somebody has published. It cannot find mistakes in our own code.
