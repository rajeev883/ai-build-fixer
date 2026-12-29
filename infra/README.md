# Infrastructure

`monitoring/` holds the settings of Prometheus and Grafana (stage 6). [The README](../README.md#monitoring) explains how to start them.

| File | What it is for |
| --- | --- |
| `prometheus.yml` | Settings of Prometheus |
| `alerts.yml`, `alerts_test.yml` | The warnings, and a test for them |
| `reader.sql` | Makes the database user of Grafana, which can only read |
| `grafana/` | The page, and where its numbers come from |

`kubernetes/` runs the backend and a database in a small Kubernetes on this computer (stage 7). [The README](../README.md#kubernetes) explains how to start it.

| File | What it is for |
| --- | --- |
| `cluster.yaml` | Makes the cluster with kind |
| `kustomization.yaml` | The list of the files below |
| `namespace.yaml` | A place of its own, with strict rules for containers |
| `network.yaml` | Who may talk to whom |
| `database.yaml` | PostgreSQL and its disk |
| `backend.yaml` | The backend, and how Kubernetes sees that it works |

Terraform follows in stage 7. Nothing here creates a paid resource yet.
