"""Set up the sandbox: python -m build_fixer.sandbox

It builds the Docker image, which needs the internet and takes a few minutes the first time.
It also deletes what a stopped program may have left behind. Run it again after an update.
"""

import subprocess
import sys

from build_fixer.sandbox.sandbox import DOCKERFILE, IMAGE, LABEL


def docker(*arguments: str, stdin: str = "", quiet: bool = False) -> bool:
    result = subprocess.run(  # noqa: S603
        ["docker", *arguments],  # noqa: S607
        input=stdin.encode(),
        capture_output=quiet,
    )
    return result.returncode == 0


def main() -> None:
    try:
        is_running = docker("version", quiet=True)
    except OSError:
        sys.exit("Docker was not found. Install Docker Desktop first.")
    if not is_running:
        sys.exit("Docker is not running. Start Docker Desktop and try again.")

    # Only things with our label. "prune" keeps everything that is still in use.
    label = f"label={LABEL}"
    docker("container", "prune", "--force", "--filter", label, quiet=True)
    docker("volume", "prune", "--all", "--force", "--filter", label, quiet=True)

    print("Building the sandbox image. The first time takes a few minutes.", flush=True)
    # "-" means that the Dockerfile comes through standard input, so no file is sent along.
    if not docker("build", "--tag", IMAGE, "--label", LABEL, "-", stdin=DOCKERFILE):
        sys.exit("The image could not be built. The lines above say why.")
    print("The sandbox is ready.")


if __name__ == "__main__":
    main()
