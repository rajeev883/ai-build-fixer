# Monitoring

One page in Grafana shows if the backend and the worker are running, the waiting jobs, the costs, the time and the result of each try, and warnings.

![The Grafana page after the live test: backend and worker are running, two tries, one untested fix and one pull request](images/grafana-page.png)

This picture is from the live test in the night to 2027-01-02. "Messages from GitHub" shows 9 ignored messages: GitHub sends one when a build is ordered, starts and ends, and only a failed build becomes a job.

```mermaid
flowchart LR
    backend & worker -- live numbers, OpenTelemetry --> prometheus[(Prometheus)]
    worker -- cost and result of each try --> database[(PostgreSQL)]
    prometheus --> grafana[Grafana page]
    database --> grafana
```

The monitoring is optional and starts separately. Everything else works the same without it: the costs are in the database anyway, and only the live numbers of that time are missing.

To set it up, write a `MONITORING_PASSWORD` in `.env` and start the backend once, so that the tables exist. Then run:

```
docker compose up -d --wait grafana
```

Open **http://localhost:3000**. You do not need to sign in to look. To stop only the monitoring:

```
docker compose stop grafana prometheus
```

| Guard | What it does | Where |
| --- | --- | --- |
| Local only | Grafana and Prometheus can be reached only from this computer | `compose.yaml` |
| Own database user | Grafana can read the numbers of the jobs, but not the reports or errors, and can change nothing | `infra/monitoring/reader.sql` |
| No private text | The live numbers hold only counts and times, never a log, a name or a key | `metrics.py` |
| Little memory | At most 256 MB for Prometheus and 512 MB for Grafana. In our test they used about 40 and 400 MB | `compose.yaml` |

There are four warnings, in `infra/monitoring/alerts.yml`: jobs wait but the worker is off, a job runs too long, the database does not answer, and a message was refused. They are shown only on the page. Nobody gets an email.
