"""Temporary: starts the server in several ways and shows how each one ends."""

import logging
import os
import platform
import subprocess
import sys

import anyio
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

logging.basicConfig(level=logging.DEBUG, format="    log %(name)s: %(message)s")
SERVER = [sys.executable, "-m", "build_fixer.mcp_server"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def show(text: str) -> None:
    token = os.environ.get("GITHUB_TOKEN") or "no-token"
    print(text.replace(token, "[TOKEN]"), flush=True)


def plain(name: str, flags: int, stderr: object) -> None:
    try:
        done = subprocess.run(  # type: ignore[call-overload]  # noqa: S603
            SERVER, input=b"", stdout=subprocess.PIPE, stderr=stderr, creationflags=flags, timeout=30
        )
        show(f"{name}: exit {done.returncode}, out {done.stdout!r}, err {(done.stderr or b'')[-1500:]!r}")
    except Exception as error:
        show(f"{name}: {error!r}")


async def sdk(name: str, errlog: object) -> None:
    try:
        parameters = StdioServerParameters(command=SERVER[0], args=SERVER[1:], env=dict(os.environ))
        async with Client(stdio_client(parameters, errlog=errlog)) as client:  # type: ignore[arg-type]
            show(f"{name}: works, {len((await client.list_tools()).tools)} tools")
    except BaseException as error:
        while isinstance(error, BaseExceptionGroup):
            error = error.exceptions[0]
        show(f"{name}: {error!r}")


show(f"{sys.version} {platform.platform()}")
show(f"executable {sys.executable}, base {sys.base_prefix}")
show(f"terminal in/out/err {[s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr)]}")
plain("1 pipe", 0, subprocess.PIPE)
plain("2 pipe, no window", NO_WINDOW, subprocess.PIPE)
plain("3 terminal", 0, None)
plain("4 terminal, no window", NO_WINDOW, None)
anyio.run(sdk, "5 sdk, terminal", sys.stderr)
with open("diagnose-errors.txt", "w+", encoding="utf-8", errors="replace") as file:
    anyio.run(sdk, "6 sdk, file", file)
    file.seek(0)
    show(f"6 errors: {file.read()[-1500:]!r}")
