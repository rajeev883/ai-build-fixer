import pytest

from build_fixer.agent.explanation import Explanation, Kind, find_line, find_problems

LOG = """\
>       assert quote.discount_paise == 10_000
E       assert 0 == 10000
FAILED tests/test_pricing.py::test_discount - assert 0 == 10000"""


def explanation(*log_lines: str, file: str | None = "src/pricing.py") -> Explanation:
    return Explanation(
        is_sure=True,
        kind=Kind.FAILED_TEST,
        cause="The discount starts too late.",
        file=file,
        log_lines=list(log_lines),
    )


@pytest.mark.parametrize(
    "quote",
    [
        "E       assert 0 == 10000",
        "E assert 0 == 10000",
        "  assert quote.discount_paise == 10_000 ",
    ],
)
def test_finds_a_real_line_and_ignores_spaces(quote: str) -> None:
    line = find_line(quote, LOG)

    assert line is not None
    assert line in LOG


@pytest.mark.parametrize(
    "quote",
    [
        "E       assert 0 == 20000",
        "",
        "   ",
        "FAILED",
        # Two real lines glued together are not one real line.
        "assert quote.discount_paise == 10_000 E assert 0 == 10000",
    ],
)
def test_refuses_an_invented_or_useless_line(quote: str) -> None:
    assert find_line(quote, LOG) is None


def test_accepts_real_proof() -> None:
    proof = explanation("E assert 0 == 10000")

    assert find_problems(proof, log=LOG, seen="File src/pricing.py (modified)") == []
    without_file = explanation("E assert 0 == 10000", file=None)
    assert find_problems(without_file, log=LOG, seen="") == []


def test_names_every_problem() -> None:
    one_wrong = explanation("E assert 0 == 10000", "invented line", file="src/other.py")

    [line, file] = find_problems(one_wrong, log=LOG, seen="File src/pricing.py (modified)")

    assert "invented line" in line
    assert "src/other.py" in file


@pytest.mark.parametrize("file", ["", " "])
def test_an_empty_file_name_is_not_a_file(file: str) -> None:
    proof = explanation("E assert 0 == 10000", file=file)

    assert len(find_problems(proof, log=LOG, seen="anything")) == 1


def test_refuses_an_explanation_without_a_line() -> None:
    assert find_problems(explanation(file=None), log=LOG, seen="") == [
        "There is no line from the log."
    ]
