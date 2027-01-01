# Sandbox

The code of a repository can do anything, so its tests never run directly on the computer. They run in Docker containers, one after the other. Lint, formatting and types run after the tests, each one in a container of its own:

| | 1. Install | 2. Tests and other checks |
| --- | --- | --- |
| What it does | Unpacks the code and downloads the packages from `uv.lock` | Runs the tests |
| Runs code of the repository? | No | Yes |
| Internet | Yes | No |
| Disk | Can write only to one volume, which is deleted at the end | Can only read, except for temporary files |
| Time limit | 7 minutes | 2 minutes for each check |

All containers have these guards:

| Guard | What it does |
| --- | --- |
| No secrets | They get no key, no setting of our program and no folder of the computer |
| Limits | 1 GB of memory, one processor core and 256 processes. Only one container runs at a time |
| Few rights | A normal user instead of root, without any special right |
| Fixed command | The command comes from `config/sandbox.toml`, never from the AI model or a log |

The guards are in `src/build_fixer/sandbox/sandbox.py`. The tests in `tests/sandbox/test_docker.py` attack a real container: they try to reach the internet, write to the disk, use too much memory and run forever.

To set up the sandbox, start Docker Desktop and run this once in the project folder:

```
python -m uv run python -m build_fixer.sandbox
```

Then try it with the real GitHub. The broken build must fail, and the default branch must pass:

```
python -m uv run --env-file .env python scripts/live_check.py --sandbox
```

**What it cannot do:** it works only for Python projects with a `uv.lock` file and ready-made packages. A test that needs the internet or writes into the project folder fails here, although it may pass on GitHub. Docker containers share the core of their system, so a rare bug in it could still let code out.
