"""The agent: a LangGraph graph that finds the cause of one failed build and writes a fix.

    collect -> investigate <-> look_up
                    |
                 explain <-> check -> open_file -> test_broken -> write_fix <-> check_fix
                                                                       ^            |
                                                                       +-------- test_fix -> end

Only "investigate", "explain" and "write_fix" ask the model. The other steps are normal code.
After most steps, the agent can also stop without a fix, or with a fix that is not tested.
"""

from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph

from build_fixer.agent.budget import Budget
from build_fixer.agent.config import AgentConfig
from build_fixer.agent.errors import (
    AgentError,
    BadAnswerError,
    LimitReachedError,
    ModelError,
    ProtectedFileError,
    ToolFailedError,
)
from build_fixer.agent.explanation import Explanation, Kind, find_line, find_problems
from build_fixer.agent.fix import Fix, apply_fix
from build_fixer.agent.limits import Usage
from build_fixer.agent.prompts import (
    EXPLAIN,
    FIX,
    INVESTIGATE,
    all_facts,
    build_facts,
    fix_facts,
    mark,
    new_boundary,
)
from build_fixer.agent.proof import (
    count_tests,
    describe_run,
    find_test_problem,
    why_not_testable,
)
from build_fixer.agent.protected import check_protected_file
from build_fixer.agent.reading import shorten_end, show_changes, show_logs, show_lookup
from build_fixer.agent.tools import BuildTools

LOOKUP_TOOLS = ("read_file", "search_code")
MAX_LOOKUP_ROUNDS = 3
MAX_LOOKUPS_IN_ONE_ROUND = 3
MAX_EXPLAIN_TRIES = 2
MAX_FIX_TRIES = 2


@dataclass(frozen=True)
class Report:
    """The result for one failed build."""

    run_id: int
    title: str
    url: str
    # None if every explanation failed the check. "problems" then says why.
    explanation: Explanation | None
    # The real lines of the log, and not the model's copy of them.
    log_lines: list[str]
    problems: list[str]
    # A fix that passed our checks
    fix: Fix | None
    diff: str
    # Why there is no fix. Empty if there is one, or if no cause was found.
    no_fix_reasons: list[str]
    # The last line of the tests in the sandbox, without and with the fix
    tests_before: str
    tests_after: str
    # Why the fix is not tested. Empty if it is tested and all tests pass, or if there is no fix.
    not_tested_reason: str
    usage: Usage
    # Set if the AI model could not be used for the fix. Then the missing fix says nothing
    # about the agent, and the evaluation must not count this build.
    model_problem: str = ""
    # The whole new text of the file, if there is a fix
    fixed_text: str = ""
    # The address of the pull request, or why there is none. Both are empty if nobody asked for one.
    pull_request_url: str = ""
    no_pull_request_reason: str = ""


class State(TypedDict):
    run_id: int | None
    run: dict[str, Any]
    log: str
    # Part of the tags around all text from outside.
    boundary: str
    facts: str
    messages: list[AnyMessage]
    rounds: int
    characters_left: int
    findings: list[str]
    tries: int
    explanation: Explanation | None
    problems: list[str]
    file_text: str
    fix_tries: int
    fix: Fix | None
    diff: str
    no_fix_reasons: list[str]
    # True if another try to write a fix is useless.
    no_fix_is_final: bool
    model_problem: str
    fixed_text: str
    tests_before: str
    ran_before: int
    tests_after: str
    not_tested_reason: str


async def explain_build(
    config: AgentConfig, model: BaseChatModel, tools: BuildTools, run_id: int | None = None
) -> Report:
    """Explain one failed build and write a fix if possible. It changes nothing.

    Without a run_id, it takes the newest failed build.
    """
    budget = Budget(config.limits, config.price)
    start = State(
        run_id=run_id,
        run={},
        log="",
        boundary=new_boundary(),
        facts="",
        messages=[],
        rounds=0,
        characters_left=config.reading.max_lookup_characters,
        findings=[],
        tries=0,
        explanation=None,
        problems=[],
        file_text="",
        fix_tries=0,
        fix=None,
        diff="",
        no_fix_reasons=[],
        no_fix_is_final=False,
        model_problem="",
        fixed_text="",
        tests_before="",
        ran_before=0,
        tests_after="",
        not_tested_reason="",
    )
    end = await _build_graph(_Steps(config, model, tools, budget)).ainvoke(start)
    explanation: Explanation | None = None if end["problems"] else end["explanation"]
    has_fix = end["fix"] is not None and not end["no_fix_reasons"]
    return Report(
        run_id=end["run"]["run_id"],
        title=end["run"]["title"],
        url=end["run"]["url"],
        explanation=explanation,
        log_lines=_real_lines(explanation, end["log"]),
        problems=end["problems"],
        fix=end["fix"] if has_fix else None,
        diff=end["diff"] if has_fix else "",
        no_fix_reasons=end["no_fix_reasons"],
        tests_before=end["tests_before"],
        tests_after=end["tests_after"] if has_fix else "",
        not_tested_reason=end["not_tested_reason"] if has_fix else "",
        usage=budget.usage,
        model_problem=end["model_problem"],
        fixed_text=end["fixed_text"] if has_fix else "",
    )


def _build_graph(steps: "_Steps") -> Any:
    graph = StateGraph(State)
    graph.add_node("collect", steps.collect)
    graph.add_node("investigate", steps.investigate)
    graph.add_node("look_up", steps.look_up)
    graph.add_node("explain", steps.explain)
    graph.add_node("check", steps.check)
    graph.add_node("open_file", steps.open_file)
    graph.add_node("test_broken", steps.test_broken)
    graph.add_node("write_fix", steps.write_fix)
    graph.add_node("check_fix", steps.check_fix)
    graph.add_node("test_fix", steps.test_fix)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "investigate")
    graph.add_conditional_edges("investigate", _after_investigate, ["look_up", "explain"])
    graph.add_conditional_edges("look_up", _after_look_up, ["investigate", "explain"])
    graph.add_edge("explain", "check")
    graph.add_conditional_edges("check", _after_check, ["explain", "open_file", END])
    graph.add_conditional_edges("open_file", _after_open_file, ["test_broken", END])
    graph.add_edge("test_broken", "write_fix")
    graph.add_conditional_edges("write_fix", _after_write_fix, ["check_fix", END])
    graph.add_conditional_edges("check_fix", _after_check_fix, ["write_fix", "test_fix", END])
    graph.add_conditional_edges("test_fix", _after_test_fix, ["write_fix", END])
    return graph.compile()


def _after_investigate(state: State) -> Literal["look_up", "explain"]:
    last = state["messages"][-1]
    wants_more = isinstance(last, AIMessage) and (last.tool_calls or last.invalid_tool_calls)
    return "look_up" if wants_more else "explain"


def _after_look_up(state: State) -> Literal["investigate", "explain"]:
    return "investigate" if state["rounds"] < MAX_LOOKUP_ROUNDS else "explain"


def _after_check(state: State) -> str:
    if state["problems"]:
        return "explain" if state["tries"] < MAX_EXPLAIN_TRIES else END
    explanation = state["explanation"]
    return "open_file" if explanation is not None and explanation.is_sure else END


def _after_open_file(state: State) -> str:
    return END if state["no_fix_reasons"] else "test_broken"


def _after_write_fix(state: State) -> str:
    return END if state["no_fix_is_final"] else "check_fix"


def _after_check_fix(state: State) -> str:
    if state["no_fix_reasons"]:
        return _try_again(state)
    return END if state["not_tested_reason"] else "test_fix"


def _after_test_fix(state: State) -> str:
    return _try_again(state) if state["no_fix_reasons"] else END


def _try_again(state: State) -> str:
    return "write_fix" if state["fix_tries"] < MAX_FIX_TRIES else END


class _Steps:
    """The steps of the graph. Each one gets the state and returns what it changed."""

    def __init__(
        self, config: AgentConfig, model: BaseChatModel, tools: BuildTools, budget: Budget
    ) -> None:
        self._reading = config.reading
        self._fix_limits = config.fix
        self._model = model
        self._tools = tools
        self._budget = budget

    async def collect(self, state: State) -> dict[str, Any]:
        """Get what every build needs, without asking the model."""
        found = await self._tools.call("list_failed_runs", limit=30)
        wanted = state["run_id"]
        run = next((run for run in found["runs"] if wanted in (None, run["run_id"])), None)
        if run is None:
            which = "no failed builds" if wanted is None else f"no failed build {wanted}"
            raise AgentError(f"There is {which} among the last 30 in this repository.")

        logs = await self._tools.call("get_run_logs", run_id=run["run_id"], last_lines=400)
        if not logs["failed_jobs"]:
            raise AgentError("This build has no failed job, so there is no log to read.")
        changes = await self._tools.call("get_recent_changes", ref=run["commit_sha"], limit=3)

        log = show_logs(logs, self._reading.max_log_characters)
        facts = build_facts(
            run["title"],
            log,
            show_changes(changes, self._reading.max_changes_characters),
            state["boundary"],
        )
        return {
            "run": run,
            "log": log,
            "facts": facts,
            "messages": [SystemMessage(INVESTIGATE), HumanMessage(facts)],
        }

    async def investigate(self, state: State) -> dict[str, Any]:
        """Let the model decide what code it needs to see."""
        tools = await self._tools.describe(LOOKUP_TOOLS, hidden=self._fixed(state))
        try:
            answer = await self._budget.ask(self._model.bind_tools(tools), state["messages"])
        except BadAnswerError:
            # A lookup went wrong. The log and the changes may still be enough.
            answer = AIMessage("ready")
        return {"messages": [*state["messages"], answer]}

    async def look_up(self, state: State) -> dict[str, Any]:
        """Run the lookups that the model asked for, inside our limits."""
        last = state["messages"][-1]
        assert isinstance(last, AIMessage)  # noqa: S101 - _after_investigate has checked it
        messages = list(state["messages"])
        findings = list(state["findings"])
        left = state["characters_left"]

        for number, call in enumerate(last.tool_calls):
            if call["name"] not in LOOKUP_TOOLS:
                text = "This tool does not exist."
            elif number >= MAX_LOOKUPS_IN_ONE_ROUND or left <= 0:
                text = "No more lookups are allowed."
            else:
                try:
                    answer = await self._tools.call(
                        call["name"], **(call["args"] | self._fixed(state))
                    )
                    found = show_lookup(call["name"], answer)
                    text = shorten_end(found, left)
                    findings.append(text)
                    left -= len(found)
                    text = mark("code", text, state["boundary"])
                except ToolFailedError as error:
                    text = shorten_end(str(error), 500)
            messages.append(ToolMessage(text, tool_call_id=call["id"]))
        for broken in last.invalid_tool_calls:
            messages.append(ToolMessage("The inputs are not correct.", tool_call_id=broken["id"]))
        # Without space for more text, another round would be useless.
        rounds = state["rounds"] + 1 if left > 0 else MAX_LOOKUP_ROUNDS
        return {
            "messages": messages,
            "findings": findings,
            "characters_left": left,
            "rounds": rounds,
        }

    async def explain(self, state: State) -> dict[str, Any]:
        """Ask for the cause and the proof."""
        # A new, shorter question. Groq does not allow a form and tools in the same call.
        prompt = [
            SystemMessage(EXPLAIN),
            HumanMessage(
                all_facts(state["facts"], state["findings"], state["problems"], state["boundary"])
            ),
        ]
        explanation: Explanation | None
        try:
            explanation = await self._budget.ask_for(Explanation, self._model, prompt)
        except BadAnswerError:
            explanation = None
        return {"explanation": explanation, "tries": state["tries"] + 1}

    async def check(self, state: State) -> dict[str, Any]:
        """Check the proof with normal code. A model must not check itself."""
        explanation = state["explanation"]
        if explanation is None:
            return {"problems": ["The answer did not have the right form."]}
        if not explanation.is_sure:
            return {"problems": []}
        seen = "\n".join([state["facts"], *state["findings"]])
        return {"problems": find_problems(explanation, log=state["log"], seen=seen)}

    async def open_file(self, state: State) -> dict[str, Any]:
        """Decide with normal code if the agent may fix this, and read the file."""
        explanation = _sure(state)
        path = explanation.file
        if explanation.kind == Kind.FLAKY_TEST:
            return _no_fix("A test that only sometimes fails needs a person.")
        if path is None:
            return _no_fix("The agent does not know which file has the mistake.")
        try:
            check_protected_file(path)
        except ProtectedFileError as error:
            return _no_fix(f"The agent must not change this file. {error}")
        if not path.endswith(".py"):
            return _no_fix("The agent can fix only Python files.")
        try:
            file = await self._tools.call(
                "read_file", path=path, max_lines=1000, **self._fixed(state)
            )
        except ToolFailedError as error:
            return _no_fix(str(error))
        if file["secrets_removed"]:
            # The agent does not see the secret, so its fix would delete it from the file.
            return _no_fix(
                f"{path} holds something that looks like a secret. A person must fix it."
            )
        if file["is_cut"] or len(file["text"]) > self._fix_limits.max_file_characters:
            return _no_fix(f"{path} is too long for the agent.")
        return {"file_text": file["text"]}

    async def test_broken(self, state: State) -> dict[str, Any]:
        """Run the tests without a fix. Only if they fail like the build can they prove a fix."""
        try:
            result = await self._tools.call("run_tests_in_sandbox", **self._fixed(state))
        except ToolFailedError as error:
            return {"not_tested_reason": str(error)}
        count = count_tests(result["output"])
        reason = why_not_testable(result, _real_lines(_sure(state), state["log"]))
        return {
            "tests_before": describe_run(result),
            "ran_before": count.ran if count else 0,
            "not_tested_reason": reason or "",
        }

    async def write_fix(self, state: State) -> dict[str, Any]:
        """Ask for the smallest change in the file that has the mistake."""
        explanation = _sure(state)
        prompt = [
            SystemMessage(FIX),
            HumanMessage(
                fix_facts(
                    state["facts"],
                    cause=explanation.cause,
                    path=explanation.file or "",
                    text=state["file_text"],
                    problems=state["no_fix_reasons"],
                    boundary=state["boundary"],
                )
            ),
        ]
        tries = {"fix_tries": state["fix_tries"] + 1}
        try:
            fix = await self._budget.ask_for(Fix, self._model, prompt)
        except BadAnswerError:
            return tries | {"fix": None}
        except (LimitReachedError, ModelError) as error:
            # The cause is already known, and the person should still get it.
            problem = str(error) if isinstance(error, ModelError) else ""
            return tries | _no_fix(str(error)) | {"model_problem": problem}
        if not fix.can_fix:
            return tries | _no_fix(f"The model sees no fix in this file. {fix.summary}")
        return tries | {"fix": fix}

    async def check_fix(self, state: State) -> dict[str, Any]:
        """Check the fix with normal code. This does not show that it works."""
        fix = state["fix"]
        if fix is None:
            return {"no_fix_reasons": ["The fix did not have the right form."]}
        path = _sure(state).file or ""
        applied = apply_fix(fix, path=path, text=state["file_text"], limits=self._fix_limits)
        return {
            "diff": applied.diff,
            "fixed_text": applied.new_text or "",
            "no_fix_reasons": applied.problems,
        }

    async def test_fix(self, state: State) -> dict[str, Any]:
        """Run the same tests with the fix. Only normal code decides if it works."""
        changed_file = {"path": _sure(state).file, "text": state["fixed_text"]}
        try:
            result = await self._tools.call(
                "run_tests_in_sandbox", changed_file=changed_file, **self._fixed(state)
            )
        except ToolFailedError as error:
            return {"not_tested_reason": str(error)}
        problem = find_test_problem(result, ran_before=state["ran_before"])
        if problem is not None:
            # The next question starts from the old file, so show what was tried.
            return {"no_fix_reasons": [f"This change was tried:\n{state['diff']}", problem]}
        return {"tests_after": describe_run(result)}

    @staticmethod
    def _fixed(state: State) -> dict[str, Any]:
        # The code must be the code that failed, not the newest code.
        return {"ref": state["run"]["commit_sha"]}


def _sure(state: State) -> Explanation:
    explanation = state["explanation"]
    assert explanation is not None  # noqa: S101 - _after_check has checked it
    return explanation


def _real_lines(explanation: Explanation | None, log: str) -> list[str]:
    quotes = explanation.log_lines if explanation else []
    return [line for quote in quotes if (line := find_line(quote, log))]


def _no_fix(reason: str) -> dict[str, Any]:
    return {"no_fix_reasons": [reason], "no_fix_is_final": True}
