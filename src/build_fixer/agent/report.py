"""Writes the result of the agent as text for the terminal."""

from build_fixer.agent.graph import Report


def write_report(report: Report) -> str:
    explanation = report.explanation
    lines = [f"Build: {report.title}", f"Link:  {report.url}", ""]
    if explanation is None:
        lines += ["Result: NO CAUSE. The agent could not prove its answer:"]
        lines += [f"  - {problem}" for problem in report.problems]
    else:
        lines += [
            "Result: CAUSE FOUND" if explanation.is_sure else "Result: NOT SURE",
            f"Kind:   {explanation.kind.replace('_', ' ')}",
            f"File:   {explanation.file or 'not known'}",
            "",
            explanation.cause,
        ]
    if report.log_lines:
        lines += ["", "Lines in the log:"]
        lines += [f"  | {line}" for line in report.log_lines]
    if report.fix is not None:
        lines += ["", "Suggested fix, NOT TESTED yet:", report.fix.summary, ""]
        lines += [f"  {line.expandtabs(4)}" for line in report.diff.split("\n")]
    elif report.no_fix_reasons:
        lines += ["", "No fix:"]
        lines += [f"  - {reason}" for reason in report.no_fix_reasons]
    lines += [
        "",
        "A person must check this. The lines are really in the log, but the cause can be wrong."
        if report.log_lines
        else "A person must look at this build.",
        f"Used:  {report.usage.model_calls} model calls, "
        f"${report.usage.cost_usd:.4f} at the normal price",
    ]
    return "\n".join(_printable(line) for line in lines)


def _printable(text: str) -> str:
    """Remove control characters: text from a log or a model could play tricks on a terminal."""
    return "".join(character for character in text if character.isprintable() or character == "\n")
