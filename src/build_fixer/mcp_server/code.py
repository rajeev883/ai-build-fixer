"""Works on code that GitHub sent us: checks paths, searches an archive, shortens text.

Nothing is written to disk and nothing is run.
"""

import io
import tarfile
import zlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import quote

from build_fixer.mcp_server.errors import GitHubError, SecretFileError, UnsafePathError
from build_fixer.mcp_server.redact import remove_secrets_from_code

MAX_FILE_BYTES = 1_000_000
# A small archive can unpack to something huge, so the unpacked size has its own limit.
MAX_UNPACKED_BYTES = 200_000_000
MAX_LINE_CHARACTERS = 300

_SECRET_NAMES = {
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
}
_SECRET_ENDINGS = {".pem", ".key", ".p12", ".pfx", ".tfvars", ".tfstate"}
_HARMLESS_ENDINGS = {".example", ".sample", ".template"}


def holds_secrets(path: str) -> bool:
    """True for files that usually hold secrets. It looks only at the name of the file."""
    name = PurePosixPath(path.lower())
    if name.suffix in _HARMLESS_ENDINGS:
        return False
    return (
        name.name in _SECRET_NAMES
        or name.name.startswith(".env.")
        or name.suffix in _SECRET_ENDINGS
    )


def refuse_secret_file(path: str) -> None:
    if holds_secrets(path):
        raise SecretFileError("This kind of file usually holds secrets, so it is not shown.")


def to_url_path(text: str) -> str:
    """Make a file path or branch name safe to use inside a web address.

    ".." could climb out of the allowed repository, and "?" could change the request.
    """
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise UnsafePathError(
            "Write the path or ref from the top of the repository, such as src/app.py, "
            "with no '..' and no '/' at the start or end."
        )
    return "/".join(quote(part, safe="") for part in parts)


@dataclass
class SearchResult:
    total_matches: int = 0
    skipped_files: int = 0
    # Path, line number and text of each line
    matches: list[tuple[str, int, str]] = field(default_factory=list)


def refuse_huge_archive(archive: bytes) -> None:
    """Look at the unpacked size before the sandbox unpacks the archive."""
    unpacked_bytes = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
            for member in tar:
                unpacked_bytes += member.size
                if unpacked_bytes > MAX_UNPACKED_BYTES:
                    raise GitHubError("The repository is too large to test.")
    except (tarfile.TarError, EOFError, OSError, zlib.error) as error:
        raise GitHubError("GitHub sent an archive that cannot be read.") from error


def to_file_bytes(text: str, original: bytes) -> bytes:
    """Turn the new text of a file into bytes, with the line ends of the original.

    read_file does not show the line break at the end or the line ends of Windows, so this puts
    them back. Otherwise the fix would change more than it says.
    """
    content = text.encode()
    if original.endswith(b"\n") and not content.endswith(b"\n"):
        content += b"\n"
    if b"\r\n" in original:
        content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return content


def replace_file(archive: bytes, path: str, text: str) -> bytes:
    """Return a copy of the archive in which one file has another text.

    The file must already be there. Call refuse_huge_archive() first.
    """
    was_replaced = False
    result = io.BytesIO()
    with (
        tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as old,
        tarfile.open(fileobj=result, mode="w:gz", compresslevel=1) as new,
    ):
        for member in old:
            file = old.extractfile(member) if member.isfile() else None
            if file is not None and member.name.partition("/")[2] == path:
                original = file.read()
                content = to_file_bytes(text, original)
                member.size = len(content)
                file = io.BytesIO(content)
                was_replaced = True
            new.addfile(member, file)
    if not was_replaced:
        raise GitHubError("The file to change is not in the repository.")
    return result.getvalue()


def search_archive(archive: bytes, text: str, *, limit: int) -> SearchResult:
    """Find the lines that contain the text. Upper and lower case do not matter."""
    result = SearchResult()
    wanted = text.casefold()
    unpacked_bytes = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
            for member in tar:
                unpacked_bytes += member.size
                if unpacked_bytes > MAX_UNPACKED_BYTES:
                    raise GitHubError("The repository is too large to search.")
                if not member.isfile():
                    continue
                # GitHub puts everything in one folder named after the repository and commit.
                path = member.name.partition("/")[2]
                file = tar.extractfile(member)
                if file is None or member.size > MAX_FILE_BYTES or holds_secrets(path):
                    result.skipped_files += 1
                    continue
                content = file.read()
                if b"\0" in content:
                    result.skipped_files += 1
                    continue
                _search_file(result, path, content, wanted, limit)
    except (tarfile.TarError, EOFError, OSError, zlib.error) as error:
        raise GitHubError("GitHub sent an archive that cannot be read.") from error
    return result


def _search_file(result: SearchResult, path: str, content: bytes, wanted: str, limit: int) -> None:
    text = content.decode("utf-8", errors="replace")
    if wanted not in text.casefold():
        return
    # Before searching, so nobody can guess a secret by asking if a text is there.
    text = remove_secrets_from_code(text, path)
    for number, line in enumerate(split_lines(text), start=1):
        if wanted in line.casefold():
            result.total_matches += 1
            if len(result.matches) < limit:
                result.matches.append((path, number, shorten(line.rstrip(), MAX_LINE_CHARACTERS)))


def split_lines(text: str) -> list[str]:
    """Split like an editor does, so that the line numbers match."""
    lines = text.replace("\r\n", "\n").split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def shorten(text: str, length: int) -> str:
    return text if len(text) <= length else text[:length] + "... (cut)"
