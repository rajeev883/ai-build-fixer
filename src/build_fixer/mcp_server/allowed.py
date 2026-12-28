"""The allowed list: the only repositories the tools may touch."""

from collections.abc import Iterable

from build_fixer.mcp_server.errors import RepositoryNotAllowedError


class AllowedRepositories:
    def __init__(self, repositories: Iterable[str]) -> None:
        # GitHub ignores upper and lower case in repository names, so we do too.
        self._by_lowercase = {name.lower(): name for name in repositories}

    def require(self, repository: str) -> str:
        """Return the name as written in our settings, or raise an error if it is not there.

        Callers must use the returned name. Then text from the model never reaches a web address.
        """
        allowed = self._by_lowercase.get(repository.lower())
        if allowed is None:
            names = ", ".join(sorted(self._by_lowercase.values()))
            raise RepositoryNotAllowedError(
                f"This repository is not in the allowed list. Allowed: {names}"
            )
        return allowed
