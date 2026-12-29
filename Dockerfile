# The image of the backend. The worker is not made for it: it needs Docker for the sandbox.
# Pinned to an exact version, because a tag can be moved to another image.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
RUN pip install --no-cache-dir --only-binary :all: uv==0.13.9
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /app
# The packages change less often than our code, so Docker can use this layer again.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# Start again with a clean image and take over only what is needed to run.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
WORKDIR /app
# Nothing is installed any more from here on, and pip brings old packages with known holes.
RUN pip uninstall --yes --root-user-action=ignore pip
COPY --from=build /app/.venv /app/.venv
# Without this setting, the backend would answer only inside its own container.
ENV BACKEND_HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:/usr/local/bin:/usr/bin:/bin
# A number and not a name, so Kubernetes can see that it is not root.
USER 10001
EXPOSE 8000
CMD ["python", "-m", "build_fixer.backend"]
