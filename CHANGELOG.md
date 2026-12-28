# Changelog

Important changes to this project are written here, newest first.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Folder structure for the MCP server, agent, sandbox, backend, tests, evaluation and infrastructure.
- README with the goal, the safety rules and the stages.
- Decision log in `docs/decisions.md`.
- `.env.example` with setting names only, and a `.gitignore` that keeps `.env` and key files out of Git.
- Automatic checks on every pull request: lint, types, tests and secret scan.
- `pyproject.toml` with the project settings, and `uv.lock` with the exact version of every tool.
- First tests: every part can be imported, and `.env.example` contains no values.
