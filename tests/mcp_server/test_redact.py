"""What remove_secrets() must do. No secret here is real.

Each fake secret is built from two parts, so secret scanners do not mistake it for a real one.
"""

from pathlib import Path

import pytest

from build_fixer.mcp_server.redact import remove_secrets, remove_secrets_from_code

REAL_LOG = Path(__file__).parent / "data" / "tests_job.log"

CLASSIC_TOKEN = "gh" + "p_" + "aB3" * 12
FINE_GRAINED_TOKEN = "github" + "_pat_" + "11ABC_" + "xY9" * 20
# The long form that GitHub Apps use since 2026. It has dots, dashes and underscores inside.
APP_TOKEN = "gh" + "s_" + "12345_" + "eyJh" * 10 + "." + "eyJp-_" * 10 + "." + "c2ln" * 10
AWS_KEY_ID = "AK" + "IA" + "ABCDEFGH23456723"


# Step 1: GitHub tokens
@pytest.mark.parametrize(
    "token",
    [
        pytest.param(CLASSIC_TOKEN, id="classic"),
        pytest.param(CLASSIC_TOKEN.replace("p_", "o_", 1), id="oauth"),
        pytest.param(APP_TOKEN, id="app"),
        pytest.param(FINE_GRAINED_TOKEN, id="fine-grained"),
    ],
)
def test_1_removes_github_tokens(token: str) -> None:
    assert remove_secrets(f"using {token} now") == "using [REMOVED] now"


# Step 2: AWS access key IDs
def test_2_removes_aws_key_ids() -> None:
    assert remove_secrets(f"key {AWS_KEY_ID} found") == "key [REMOVED] found"


# Step 3: "Bearer" and the value after it
def test_3_removes_bearer_values() -> None:
    line = "Authorization: Bearer " + "abc.DEF-123_xyz"

    assert remove_secrets(line) == "Authorization: Bearer [REMOVED]"


# Step 4: the password inside a web address
def test_4_removes_the_password_in_an_address() -> None:
    line = "postgresql://shop:" + "fake-pw-1" + "@db.example.com:5432/shop"

    assert remove_secrets(line) == "postgresql://shop:[REMOVED]@db.example.com:5432/shop"


# Step 5: values with a telling name. The name stays, because it can help to find the cause.
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("PASSWORD=" + "fake-pw-1", "PASSWORD=[REMOVED]"),
        ("DB_PASSWORD=" + "fake-pw-1", "DB_PASSWORD=[REMOVED]"),
        ("password: " + "fake-pw-1", "password: [REMOVED]"),
        ("client_secret=" + "fake-pw-1", "client_secret=[REMOVED]"),
        ("api_key=" + "fake-pw-1", "api_key=[REMOVED]"),
        ("API-KEY: " + "fake-pw-1", "API-KEY: [REMOVED]"),
        ("access_token=" + "fake-pw-1", "access_token=[REMOVED]"),
        ("PASSWORD=" + "fake-pw-1" + " DEBUG=true", "PASSWORD=[REMOVED] DEBUG=true"),
    ],
)
def test_5_removes_values_with_a_telling_name(line: str, expected: str) -> None:
    assert remove_secrets(line) == expected


# Step 6: private keys, which have many lines
def test_6_removes_private_keys() -> None:
    begin = "-----BEGIN RSA " + "PRIVATE KEY-----"
    end = "-----END RSA " + "PRIVATE KEY-----"
    text = f"before\n{begin}\nMIIabc\ndef+/=\n{end}\nbetween\n{begin}\nMIIxyz\n{end}\nafter"

    assert remove_secrets(text) == "before\n[REMOVED]\nbetween\n[REMOVED]\nafter"


# More forms that appear in real logs
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("gh" + "u_" + "aB3" * 12, "[REMOVED]", id="github-user-token"),
        pytest.param("gh" + "r_" + "aB3" * 12, "[REMOVED]", id="github-refresh-token"),
        pytest.param("AS" + "IA" + "ABCDEFGH23456723", "[REMOVED]", id="aws-temporary-key"),
        pytest.param(
            "AWS_SECRET_ACCESS_KEY=" + "fake/pw+1",
            "AWS_SECRET_ACCESS_KEY=[REMOVED]",
            id="aws-secret-key",
        ),
        pytest.param(
            '{"password": "' + "fake-pw-1" + '", "debug": true}',
            '{"password": [REMOVED], "debug": true}',
            id="json",
        ),
        pytest.param(
            "password='" + "two words" + "' debug",
            "password=[REMOVED] debug",
            id="value-with-space",
        ),
        pytest.param(
            "AUTHORIZATION: basic " + "ZmFrZQ==", "AUTHORIZATION: basic [REMOVED]", id="basic-auth"
        ),
        pytest.param(
            "redis://:" + "fake-pw-1" + "@cache:6379",
            "redis://:[REMOVED]@cache:6379",
            id="address-without-user",
        ),
        pytest.param(
            "https://shop:" + "fake:pw" + "@example.com",
            "https://shop:[REMOVED]@example.com",
            id="colon-in-password",
        ),
    ],
)
def test_removes_more_forms(line: str, expected: str) -> None:
    assert remove_secrets(line) == expected


def test_a_name_at_the_end_of_a_line_does_not_touch_the_next_line() -> None:
    text = "Missing secret:\nFAILED tests/test_api.py"

    assert remove_secrets(text) == text


def test_removes_every_secret_in_a_text() -> None:
    text = f"{CLASSIC_TOKEN}\n{AWS_KEY_ID}\n{CLASSIC_TOKEN}"

    assert remove_secrets(text) == "[REMOVED]\n[REMOVED]\n[REMOVED]"


@pytest.mark.parametrize(
    "line",
    [
        "",
        "FAILED tests/test_login.py::test_password_is_required - assert 401 == 200",
        "KeyError: 'token'",
        "HEAD is now at c43c2710557dcdadf3a95e0b3459bf72c189bccf",
        "Downloading https://files.example.com:443/packages/shop.whl",
    ],
)
def test_keeps_text_without_secrets(line: str) -> None:
    assert remove_secrets(line) == line


def test_keeps_a_real_log() -> None:
    """GitHub already hid two tokens in this log as ***. Those two lines may change."""
    before = REAL_LOG.read_text(encoding="utf-8").splitlines()
    after = remove_secrets("\n".join(before)).splitlines()

    assert len(after) == len(before)
    changed = [old for old, new in zip(before, after, strict=True) if old != new]
    assert [line for line in changed if "***" not in line] == []


@pytest.mark.parametrize(
    "key",
    [
        pytest.param("gs" + "k_" + "a1B2" * 13, id="groq"),
        pytest.param("s" + "k-proj-" + "a1_B-" * 10, id="openai"),
        pytest.param("xo" + "xb-1234567890-abcdef", id="slack"),
        pytest.param("AI" + "za" + "a1B" * 11 + "xy", id="google"),
        pytest.param("gl" + "pat-" + "a1B2" * 5, id="gitlab"),
        pytest.param("ey" + "JhbGciOiJI." + "ey" + "JzdWIiOiIx.c2lnbmF0dXJl", id="jwt"),
    ],
)
def test_7_removes_keys_of_other_services_without_a_name(key: str) -> None:
    assert remove_secrets(f"Using {key} now") == "Using [REMOVED] now"
    assert remove_secrets_from_code(f"use('{key}')", "a.py") == "use('[REMOVED]')"


@pytest.mark.parametrize("text", ["disk-usage-of-a-very-long-name-2", "risk-sk-learn-is-a-name"])
def test_7_keeps_names_that_only_look_like_keys(text: str) -> None:
    assert remove_secrets(text) == text


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        ("a.py", "password = 'fake-pw-1'", 'password = "[REMOVED]"'),
        ("a.py", 'api_key: str = "fake-pw-1"', 'api_key: str = "[REMOVED]"'),
        ("a.py", '{"secret": "fake-pw-1"}', '{"secret": "[REMOVED]"}'),
        ("a.py", 'login(token=b"fake-pw-1")', 'login(token=b"[REMOVED]")'),
        ("a.py", '"postgres://shop:fake-pw-1@db"', '"postgres://shop:[REMOVED]@db"'),
        ("app.yaml", "password: fake-pw-1", "password: [REMOVED]"),
        ("app.ini", "DB_PASSWORD=fake-pw-1", "DB_PASSWORD=[REMOVED]"),
    ],
)
def test_8_removes_secrets_from_code(path: str, text: str, expected: str) -> None:
    assert remove_secrets_from_code(text, path) == expected


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("a.py", "token = load_token()"),
        ("a.py", "def login(password: str, token: str | None = None) -> bool:"),
        ("a.py", 'api_key = os.environ["API_KEY"]'),
        ("a.py", 'headers = {"Authorization": f"Bearer {token}"}'),
        ("a.py", 'url = f"postgres://{user}:{password}@{host}"'),
        ("a.py", "if password == other:"),
        ("checks.yml", "token: ${{ secrets.GITHUB_TOKEN }}"),
        ("checks.yml", "id-token: write"),
    ],
)
def test_8_keeps_code_that_holds_no_secret(path: str, text: str) -> None:
    assert remove_secrets_from_code(text, path) == text


def test_8_the_line_numbers_stay_right() -> None:
    key = "-----BEGIN PRIVATE" + " KEY-----\nabc\ndef\n-----END PRIVATE KEY-----"
    text = f"one\n{key}\nlast\n"

    assert remove_secrets_from_code(text, "a.py") == "one\n[REMOVED]\n\n\n\nlast\n"
