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
        lines += ["", "Suggested fix:", report.fix.summary, ""]
        lines += [f"  {line.expandtabs(4)}" for line in report.diff.split("\n")]
        lines += [""]
        if report.not_tested_reason:
            lines += [f"This fix is NOT TESTED. {report.not_tested_reason}"]
        else:
            lines += [
                "Tests in the sandbox:",
                f"  without the fix: {report.tests_before}",
                f"  with the fix:    {report.tests_after}",
            ]
    elif report.no_fix_reasons:
        lines += ["", "No fix:"]
        lines += [
            f"  - {line}" if number == 0 else f"    {line}"
            for reason in report.no_fix_reasons
            for number, line in enumerate(reason.expandtabs(4).split("\n"))
        ]
    if report.pull_request_url:
        lines += ["", f"Pull request: {report.pull_request_url}"]
    elif report.no_pull_request_reason:
        lines += ["", f"No pull request. {report.no_pull_request_reason}"]
    lines += [
        "",
        "A person must check this. The cause can be wrong, and tests do not find every mistake."
        if report.log_lines
        else "A person must look at this build.",
        f"Used:  {report.usage.model_calls} model calls, "
        f"${report.usage.cost_usd:.4f} at the normal price",
    ]
    return "\n".join(printable(line) for line in lines)


def printable(text: str) -> str:
    """Remove control characters: text from a log or a model could play tricks on a terminal."""
    # A model can write special spaces, which do not count as printable. They become normal ones.
    return "".join(
        character if character.isprintable() or character == "\n" else " "
        for character in text
        if character.isprintable() or character.isspace()
    )
