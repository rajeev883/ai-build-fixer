# Infrastructure

`monitoring/` holds the settings of Prometheus and Grafana (stage 6). [The monitoring guide](../docs/monitoring.md) explains how to start them.

| File | What it is for |
| --- | --- |
| `prometheus.yml` | Settings of Prometheus |
| `alerts.yml`, `alerts_test.yml` | The warnings, and a test for them |
| `reader.sql` | Makes the database user of Grafana, which can only read |
| `grafana/` | The page, and where its numbers come from |

`kubernetes/` runs the backend and a database in a small Kubernetes on this computer (stage 7). [The deployment guide](../docs/deployment.md#kubernetes) explains how to start it.

| File | What it is for |
| --- | --- |
| `cluster.yaml` | Makes the cluster with kind |
| `kustomization.yaml` | The list of the files below |
| `namespace.yaml` | A place of its own, with strict rules for containers |
| `network.yaml` | Who may talk to whom |
| `database.yaml` | PostgreSQL and its disk |
| `backend.yaml` | The backend, and how Kubernetes sees that it works |

## AWS demo

**This part costs money.** On 2026-12-30, the server, its address and its disk cost about $0.09 an hour together in Mumbai, at the normal price and without tax. That is about $0.40 for the 4 hours after which the server deletes itself. The steps below worked on the real AWS on 2027-01-02, see [the result](../docs/deployment.md#aws-demo).

| File in `aws/` | What it is for |
| --- | --- |
| `versions.tf`, `.terraform.lock.hcl` | Which versions of Terraform and its AWS part we use |
| `variables.tf` | What you can choose: region, size, hours, version of our code |
| `main.tf` | The network, the rights and the server |
| `setup.sh.tftpl` | Runs on the server at its first start and installs what it needs |
| `demo.sh` | Starts the cluster, the worker and the messages on the server |
| `outputs.tf` | Shows the command to enter the server |
| `tests/` | Checks the plan with a fake AWS |

You need three programs. Install them once, then open VS Code again:

```
winget install Amazon.AWSCLI
winget install Amazon.SessionManagerPlugin
winget install Hashicorp.Terraform
```

Sign in with `aws login`. It opens the browser, and no key is saved for longer than the session. `aws sts get-caller-identity` then shows your account number. `aws logout` signs out.

Stop the backend, the worker and smee on the PC first, or both computers would take the same job. Run everything in Git Bash in the project folder. Creating and starting the server uses no requests to the AI model. Only a broken build does, about 3 to 5.

1. Save the two secrets in the Parameter Store. It is free in this size:

   ```
   export AWS_REGION=ap-south-1
   MSYS_NO_PATHCONV=1 aws ssm put-parameter --name /build-fixer/env --type SecureString --value file://.env
   MSYS_NO_PATHCONV=1 aws ssm put-parameter --name /build-fixer/key --type SecureString --value file://PATH_OF_YOUR_PRIVATE_KEY
   ```

2. Create the server. Read the plan before you type `yes`:

   ```
   terraform -chdir=infra/aws init
   terraform -chdir=infra/aws apply -var "revision=$(git rev-parse origin/main)"
   ```

3. After about five minutes, enter the server with the command that Terraform shows, and start everything:

   ```
   sudo /opt/build-fixer/infra/aws/demo.sh YOUR_SMEE_ADDRESS
   sudo journalctl -fu worker
   ```

4. **Delete everything**, also if the server has already deleted itself:

   ```
   terraform -chdir=infra/aws destroy -var "revision=$(git rev-parse origin/main)"
   MSYS_NO_PATHCONV=1 aws ssm delete-parameters --names /build-fixer/env /build-fixer/key
   ```

   Then look at the EC2 page of the AWS website, in the region Mumbai. The server `ai-build-fixer-demo` must be `Terminated` or gone. Other servers on this page do not belong to this project.
