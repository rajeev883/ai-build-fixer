import pytest

from build_fixer.agent.config import FixLimits
from build_fixer.agent.fix import AppliedFix, Edit, Fix, apply_fix

TEXT = """\
def discount(subtotal, limit):
    if subtotal > limit:
        return 10
    return 0
"""
LIMITS = FixLimits(max_changed_lines=3, max_file_characters=1000)


def apply(*edits: tuple[str, str]) -> AppliedFix:
    fix = Fix(
        can_fix=True,
        summary="A change.",
        edits=[Edit(old_text=old, new_text=new) for old, new in edits],
    )
    return apply_fix(fix, path="src/shop.py", text=TEXT, limits=LIMITS)


def test_changes_only_the_chosen_text() -> None:
    applied = apply(("    if subtotal > limit:", "    if subtotal >= limit:"))

    assert applied.problems == []
    assert applied.new_text == TEXT.replace(">", ">=")
    assert applied.diff.startswith("--- a/src/shop.py\n+++ b/src/shop.py\n")
    assert "\n-    if subtotal > limit:\n+    if subtotal >= limit:\n" in applied.diff


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("if subtotal < limit:", "x", "not 0 times"),
        ("return", "yield", "not 2 times"),
        ("", "import os\n", "not 0 times"),
        ("return 10", "return 10", "does nothing"),
        ("return 10", "return (10", "not correct Python"),
        ("return 10", "return 10  # noqa", "switch a check off"),
        ("return 10", "return 10  # type: ignore[no-any-return]", "switch a check off"),
        ("return 10", "return 10  # flake8: noqa", "switch a check off"),
        ("return 10", "return 10  # fmt: off", "switch a check off"),
        ("return 10", "return 10  # pylint: disable=all", "switch a check off"),
        ("return 10", "import pytest; pytest.skip()", "switch a check off"),
        ("return 10", "\n".join(["return 10", *"abcd"]).replace("\n", "\n        "), "has 4 lines"),
        # Deleting code is a change too.
        (TEXT, "", "has 4 lines"),
    ],
)
def test_refuses_a_bad_fix(old: str, new: str, problem: str) -> None:
    applied = apply((old, new))

    assert applied.new_text is None
    assert problem in " ".join(applied.problems)


def test_a_fix_without_edits_does_nothing() -> None:
    assert apply().problems == ["The change does nothing."]
