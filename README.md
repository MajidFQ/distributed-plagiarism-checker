# Fault-Tolerant Distributed Plagiarism Checker

A Python service for comparing every pair of reports in a deterministic corpus. A Flask coordinator distributes work to independent helper processes and records progress in SQLite. The same Docker image runs both roles.

## How a job runs

1. The dashboard submits a seed and report count. The coordinator returns a job ID after storing 20–200 tasks.
2. Each helper builds the corpus and caches one fingerprint set per report for its current job. After removing stop words, each fingerprint pairs a word with the word two positions later.
3. Helpers compare slices of the ordered pairs where `i < j`. The slices differ by at most one pair. Each score is 1,000 times the intersection size divided by the larger set size, rounded down. Scores of 250 or higher are flagged.
4. Each task returns counts and its five highest scores. Merging these lists preserves the global top five because every omitted pair already has five peers ranked ahead of it in its own task.

An unanswered task becomes eligible for reassignment after 20 seconds. Two helpers may compute it, but only the first accepted result contributes to the totals. The coordinator reconstructs progress and per-pod counts from committed rows after a restart.

## Run locally

Use Python 3.12 from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python coordinator.py
```

Run `.venv/bin/python helper.py` in each additional terminal. Open [the dashboard](http://localhost:8000) or submit a job directly.

```bash
curl -s http://localhost:8000/jobs -H 'Content-Type: application/json' \
  -d '{"seed":1,"reports":60}'
curl -s http://localhost:8000/jobs/JOB_ID
```

Replace `JOB_ID` with the returned identifier. This example should finish with 1,770 comparisons, six flags, and a highest score of 755.

## Tests

```bash
python -m unittest -v test_checker
python test_local.py
```

The first suite checks the supplied examples, pair ranges and scoring rules. The second starts isolated HTTP processes on loopback, measures one, two and four helpers, kills processes mid-job and verifies recovery against a sequential run.

## Docker

```bash
image=majidfarooq/pdc-a3-fa23-bcs-045:v1
docker network create pdc
docker run -d --name checker --network pdc -p 127.0.0.1:8000:8000 \
  -v checker-data:/data "$image" python coordinator.py
docker run -d --name helper --network pdc \
  -e COORDINATOR_URL=http://checker:8000 "$image" python helper.py
```

Build changes with a fresh version tag, test both roles, then publish the new tag and update both image references in [the manifest](k8s/checker.yaml) with its tag and registry digest.

## Kubernetes on AWS

The target is a two-node Ubuntu k3s cluster in Sydney. Use [the k3s installation guide](https://docs.k3s.io/quick-start) with the following node names.

| Role | Node name | Responsibility |
| --- | --- | --- |
| Server | `pdc-fa23-bcs-045-master` | Coordinator, local volume and helpers |
| Agent | `pdc-fa23-bcs-045-worker` | Helpers |

On the server with k3s ServiceLB and local-path storage enabled, run the following commands.

```bash
sudo k3s kubectl apply -f k8s/checker.yaml
sudo k3s kubectl -n pdc rollout status deployment/coordinator
sudo k3s kubectl -n pdc rollout status deployment/helper
sudo k3s kubectl get nodes,pods,pvc,svc -n pdc -o wide
```

The `checker` service exposes port 8000. Helpers reach it at `http://checker:8000`. Restrict dashboard and SSH access to the operator's IP. Keep grader access files, SSH keys and kubeconfigs outside version control.

The coordinator uses a Recreate strategy and stores SQLite and its journal under `/data`. The volume survives pod replacement. Loss of the master or its disk can still interrupt the service or destroy state. The four helpers prefer an even spread across hosts and can all schedule on the master during worker loss. Each helper has a 500m CPU limit.
