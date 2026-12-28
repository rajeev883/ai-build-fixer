"""The agent: a LangGraph graph that finds the cause of one failed build.

    collect -> investigate <-> look_up
                    |
                 explain <-> check -> end

Only "investigate" and "explain" ask the model. The other steps are normal code.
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
from build_fixer.agent.errors import AgentError, BadAnswerError, ToolFailedError
from build_fixer.agent.explanation import Explanation, find_line, find_problems
from build_fixer.agent.limits import Usage
from build_fixer.agent.prompts import (
    EXPLAIN,
    INVESTIGATE,
    all_facts,
    build_facts,
    mark,
    new_boundary,
)
from build_fixer.agent.reading import shorten_end, show_changes, show_logs, show_lookup
from build_fixer.agent.tools import BuildTools

LOOKUP_TOOLS = ("read_file", "search_code")
MAX_LOOKUP_ROUNDS = 3
MAX_LOOKUPS_IN_ONE_ROUND = 3
MAX_EXPLAIN_TRIES = 2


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
    usage: Usage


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


async def explain_build(
    config: AgentConfig, model: BaseChatModel, tools: BuildTools, run_id: int | None = None
) -> Report:
    """Explain one failed build. Without a run_id, it takes the newest one."""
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
    )
    end = await _build_graph(_Steps(config, model, tools, budget)).ainvoke(start)
    explanation: Explanation | None = None if end["problems"] else end["explanation"]
    quotes = explanation.log_lines if explanation else []
    return Report(
        run_id=end["run"]["run_id"],
        title=end["run"]["title"],
        url=end["run"]["url"],
        explanation=explanation,
        log_lines=[line for quote in quotes if (line := find_line(quote, end["log"]))],
        problems=end["problems"],
        usage=budget.usage,
    )


def _build_graph(steps: "_Steps") -> Any:
    graph = StateGraph(State)
    graph.add_node("collect", steps.collect)
    graph.add_node("investigate", steps.investigate)
    graph.add_node("look_up", steps.look_up)
    graph.add_node("explain", steps.explain)
    graph.add_node("check", steps.check)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "investigate")
    graph.add_conditional_edges("investigate", _after_investigate, ["look_up", "explain"])
    graph.add_conditional_edges("look_up", _after_look_up, ["investigate", "explain"])
    graph.add_edge("explain", "check")
    graph.add_conditional_edges("check", _after_check, ["explain", END])
    return graph.compile()


def _after_investigate(state: State) -> Literal["look_up", "explain"]:
    last = state["messages"][-1]
    wants_more = isinstance(last, AIMessage) and (last.tool_calls or last.invalid_tool_calls)
    return "look_up" if wants_more else "explain"


def _after_look_up(state: State) -> Literal["investigate", "explain"]:
    return "investigate" if state["rounds"] < MAX_LOOKUP_ROUNDS else "explain"


def _after_check(state: State) -> str:
    return "explain" if state["problems"] and state["tries"] < MAX_EXPLAIN_TRIES else END


class _Steps:
    """The steps of the graph. Each one gets the state and returns what it changed."""

    def __init__(
        self, config: AgentConfig, model: BaseChatModel, tools: BuildTools, budget: Budget
    ) -> None:
        self._reading = config.reading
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

    @staticmethod
    def _fixed(state: State) -> dict[str, Any]:
        # The code must be the code that failed, not the newest code.
        return {"ref": state["run"]["commit_sha"]}
