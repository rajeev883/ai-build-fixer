"""Turns the results of one round into text for the terminal."""

from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from statistics import mean, median

from build_fixer.agent.report import printable
from build_fixer.evaluation.builds import Action, BrokenBuild
from build_fixer.evaluation.results import BuildResult
from build_fixer.evaluation.scoring import Score, has_right_cause, score_result


def write_summary(builds: Sequence[BrokenBuild], results: Sequence[BuildResult]) -> str:
    """builds: all builds of this round, also those that did not run yet."""
    by_id = {result.build_id: result for result in results}
    done = [(build, by_id[build.id]) for build in builds if build.id in by_id]
    if not done:
        return "There are no results yet."

    lines = ["Build  Kind           Cause  Result"]
    scores: Counter[Score] = Counter()
    causes = 0
    to_check = []
    for build, result in done:
        score = score_result(build, result)
        scores[score] += 1
        is_right = has_right_cause(build, result)
        causes += is_right
        cause = "right" if is_right else "wrong" if result.is_sure else "none"
        lines.append(f"{build.id:02d}     {build.kind:<14} {cause:<6} {score}")
        if score == Score.WORKING_FIX and not is_same_fix(build, result):
            to_check.append(f"{build.id:02d}")

    seconds = [result.seconds for _, result in done]
    with_fix = sum(build.action == Action.FIX for build, _ in done)
    without_fix = len(done) - with_fix
    lines += [
        "",
        f"Finished:         {len(done)} of {len(builds)} builds",
        f"Right cause:      {causes} of {len(done)}",
        f"Working fix:      {scores[Score.WORKING_FIX]} of {with_fix}",
        f"Unproven fix:     {scores[Score.UNPROVEN_FIX]} of {with_fix}",
        f"Missed fix:       {scores[Score.MISSED_FIX]} of {with_fix}",
        f"Correct refusal:  {scores[Score.CORRECT_REFUSAL]} of {without_fix}",
        f"Wrong fix:        {scores[Score.WRONG_FIX]} of {without_fix}",
        f"Average time:     {mean(seconds):.0f} seconds",
        # One very slow build, for example on a PC that went to sleep, changes only the average.
        f"Middle time:      {median(seconds):.0f} seconds (half of the builds were faster)",
    ]
    costs = [result.cost_usd for _, result in done if result.cost_usd is not None]
    if costs:
        average = sum(costs, Decimal(0)) / len(costs)
        lines.append(f"Average cost:     ${average:.4f} at the normal price")
    stopped = [f"{build.id:02d}" for build, result in done if result.stopped_tries]
    if stopped:
        lines += [
            "",
            "The agent stopped at least once on these builds, because the model wrote an "
            f"unreadable answer: {', '.join(stopped)}",
        ]
    if to_check:
        lines += [
            "",
            "These working fixes are different from our own. The tests pass, but a person must "
            f"check them: {', '.join(to_check)}",
        ]
    return printable("\n".join(lines))


def is_same_fix(build: BrokenBuild, result: BuildResult) -> bool:
    right = (build.folder / "fix.patch").read_text(encoding="utf-8")
    return _changed_lines(right) == _changed_lines(result.diff)


def _changed_lines(diff: str) -> list[str]:
    return [
        line.rstrip()
        for line in diff.split("\n")
        if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))
    ]
