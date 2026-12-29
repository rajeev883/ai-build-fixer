# Infrastructure

`monitoring/` holds the settings of Prometheus and Grafana (stage 6). [The README](../README.md#monitoring) explains how to start them.

| File | What it is for |
| --- | --- |
| `prometheus.yml` | Settings of Prometheus |
| `alerts.yml`, `alerts_test.yml` | The warnings, and a test for them |
| `reader.sql` | Makes the database user of Grafana, which can only read |
| `grafana/` | The page, and where its numbers come from |

Terraform and Kubernetes (kind) follow in stage 7. Nothing here creates a paid resource yet.
