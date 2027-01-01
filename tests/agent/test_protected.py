"""The rules for check_protected_file(). The numbers in the names are the steps in the guide."""

import pytest

from build_fixer.agent.errors import ProtectedFileError
from build_fixer.agent.protected import check_protected_file


@pytest.mark.parametrize(
    "path",
    [
        "tests/data.py",
        "tests/api/helpers.py",
        "src/shop/test/helpers.py",
        ".github/workflows/checks.yml",
        ".github/CODEOWNERS",
    ],
)
def test_1_refuses_files_in_a_protected_folder(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


@pytest.mark.parametrize("path", ["test_app.py", "src/test_pricing.py", "src/pricing_test.py"])
def test_2_refuses_tests_in_other_folders(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


@pytest.mark.parametrize("path", ["pyproject.toml", "conftest.py", "src/conftest.py", "tox.ini"])
def test_3_refuses_protected_settings(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


@pytest.mark.parametrize("path", [".env", "config/.env.production", "keys/server.pem"])
def test_4_refuses_files_that_hold_secrets(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


@pytest.mark.parametrize(
    "path", ["Tests/data.py", ".GitHub/workflows/a.yml", "Test_App.py", "PyProject.toml"]
)
def test_5_upper_and_lower_case_do_not_matter(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


@pytest.mark.parametrize(
    "path",
    [
        "src/sample_shop/pricing.py",
        "app.py",
        # These only look like tests.
        "src/latest/prices.py",
        "src/contest.py",
        "src/testing_prices.py",
        "src/setup_shop.py",
        ".env.example",
    ],
)
def test_6_allows_normal_files(path: str) -> None:
    check_protected_file(path)


@pytest.mark.parametrize(
    "path", ["tests.py", "src/tests.py", "src/test.py", "setup.py", "noxfile.py", ".ruff.toml"]
)
def test_8_refuses_more_files_that_decide_what_is_tested(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)


def test_7_the_message_names_the_file() -> None:
    with pytest.raises(ProtectedFileError, match="src/test_pricing.py"):
        check_protected_file("src/test_pricing.py")
