# Automatic checks

GitHub runs thirteen checks on every pull request and on every change to the main branch. They are defined in `.github/workflows/`. The last three also run every Monday, because a new hole can be found in code that nobody has changed.

| Check | Tool | What it looks for |
| --- | --- | --- |
| Lint | Ruff | Common mistakes, risky code and untidy formatting |
| Types | mypy | Values of the wrong type, such as text where a number is needed |
| Tests | pytest | Code that does not do what the tests expect |
| Tests on Windows | pytest | The same tests on Windows, because the project runs on a Windows PC |
| Sandbox | pytest, Docker | Ways out of the sandbox, tried in real containers |
| Database | pytest, PostgreSQL | Mistakes in the job queue, tried on a real database |
| Monitoring | pytest, Prometheus, Grafana | Pictures without numbers, wrong warnings, and too many rights for Grafana |
| Kubernetes | pytest, kind | Mistakes in the files for Kubernetes, tried in a real cluster: a new database pod, a stranger in the network, too many rights |
| Terraform | Terraform, ShellCheck | Mistakes in the files for the AWS server. It uses a fake AWS and creates nothing |
| Secret scan | Gitleaks | Keys and passwords in any commit, old ones included |
| Known holes | Trivy | Published security holes in our packages, and mistakes in our Dockerfile |
| Images of others | Trivy | The same in the images that we use. It only writes a report and never turns red because of a hole |
| Build, test and scan | Docker, pytest, Trivy | An [image of the backend](deployment.md#docker-image) that does not start, has too many rights or has a published hole |

On the main branch, one more job then publishes the image.

You do not need to run them on your own computer. If you want to, install [uv](https://docs.astral.sh/uv/) once with `python -m pip install uv`, then run these in the project folder:

```
python -m uv run ruff check
python -m uv run ruff format
python -m uv run mypy
python -m uv run pytest
```

The first run also creates a `.venv` folder with the right versions of the tools. `ruff format` tidies the files for you. The secret scan runs only on GitHub. The sandbox tests need Docker: `python -m uv run pytest -m docker`. The database tests need the running database: `python -m uv run --env-file .env pytest -m database`.
