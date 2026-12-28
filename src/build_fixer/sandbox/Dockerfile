# The image of the sandbox: Python and uv, and nothing about any repository.
# Pinned to an exact version, because a tag can be moved to another image.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
RUN pip install --no-cache-dir --only-binary :all: uv==0.13.9
# A normal user instead of root. The volume with the code is mounted on /work.
RUN useradd --uid 1000 --create-home runner && mkdir -p /work/code && chown -R runner /work
# The packages and uv's cache stay outside the code, so a repository cannot replace them.
ENV UV_PROJECT_ENVIRONMENT=/work/venv \
    UV_CACHE_DIR=/work/cache \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/work/venv/bin:/usr/local/bin:/usr/bin:/bin
USER runner
WORKDIR /work/code
