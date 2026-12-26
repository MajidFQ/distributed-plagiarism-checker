# Fault-Tolerant Distributed Plagiarism Checker

A Python service that compares every pair in a collection of reports and keeps completed work when a process dies. A browser submits a seed and report count. Four Kubernetes helpers regenerate the same synthetic corpus, compare reports in parallel and return a count of flagged pairs and the five closest matches.

![Live dashboard showing work distributed between two hosts](docs/screenshots/distributed-job.png)

*During a 6,000-report run, the dashboard groups completed work by pod and host.*

## Architecture

![Two-node k3s deployment with the coordinator and local SQLite volume on the master](docs/architecture.svg)

The AWS deployment uses two Ubuntu 24.04 instances in Sydney, Python 3.12, Flask, Requests, SQLite and k3s. Both Deployments use [the same Docker image](https://hub.docker.com/r/majidfarooq/pdc-a3-fa23-bcs-045). The command selects the role. A soft topology spread preference places helpers across both machines while allowing all four on one host. Each helper has a 500m CPU limit.

![Live output of kubectl get nodes,pods -n pdc -o wide](docs/screenshots/cluster.png)

*One coordinator on the master and two helpers per node under normal operation.*

## From submission to result

```mermaid
flowchart LR
  A["POST /jobs"] --> B["Save 20–200 ranges"]
  B --> C["POST /next"]
  C --> D["Compare a range"]
  D --> E["POST /finish"]
  C -->|"Unanswered for 20 s"| C
  E -->|"First answer"| F["Commit to SQLite"]
  E -->|"Duplicate"| G["Ignore"]
  F --> H["GET /jobs/id"]
```

A report near the beginning has more partners than one near the end. The coordinator splits the ordered pairs with `i < j` into consecutive ranges, so the largest and smallest tasks differ by at most one pair.

Each helper lowercases the text, extracts ASCII words and digits, removes the [configured stop words](checker.py), and pairs each remaining word with the word two positions later. It caches one set of these fingerprints per report for its current job.

The score is `floor(1000 × shared / max(sizeA, sizeB))`, with zero for two empty sets. Scores from 250 count as flagged. Each task returns its best five pairs even if they fall below the threshold. A discarded pair already has five pairs ranked ahead of it in its own task, so merging the short lists is sufficient.

SQLite stores task boundaries, assignment times and the first accepted answer with its pod and node. A lock serializes database access. After a restart, the coordinator derives progress from committed answers. A helper can retry a submission safely even if the original acknowledgement was lost.

## Measured performance

The supplied self-check measured the same 3,000-report workload (4,498,500 pairs) on two **c7i-flex.large** instances. Both have 2 vCPUs and 4 GiB of memory. The AWS Free plan excluded the specified t3.medium type.

| Helpers | Elapsed | Speedup |
| ---: | ---: | ---: |
| 1 | 46.7 s | 1.00× |
| 2 | 23.4 s | 2.00× |
| 4 | 13.9 s | 3.37× |

![Unmodified self-check output with cluster, answer, speed and failure results](docs/screenshots/selfcheck.png)

*The grader uses unrounded times for speedup and prints elapsed seconds to one decimal place. Each helper builds the corpus, and task assignment, SQLite commits and final aggregation still take time.*

## Failure tests

| Intervention | Observed outcome |
| --- | --- |
| Two helpers killed | The job finished correctly after two helpers were killed at 28 tasks. |
| Coordinator killed | The coordinator was killed at 16 tasks. Its replacement resumed from SQLite. |
| Worker cordoned and pods removed | The worker lost its pods at 27 tasks. The final answer was correct. |
| EC2 worker stopped | [Stop requested](docs/screenshots/worker-interruption.png) at 4.2 s. [Worker NotReady](docs/screenshots/worker-outage.png). [Job complete](docs/screenshots/worker-complete.png) at 95.5 s during shutdown. AWS reported stopped at 106.8 s. The master’s helpers completed 178 of 200 tasks. |
| All helpers scaled to zero | [141 of 200 tasks](docs/screenshots/helpers-paused.png) remained committed during a 60.49 s pause. Four new helpers finished the remaining 59. |
| Plain Docker helper killed | Progress stayed at 10 of 75 until a replacement was started manually. [Run log](docs/screenshots/docker-failure.png) |

![Completed job after restoring helpers](docs/screenshots/helpers-recovered.png)

*The 6,000-report result matched a sequential run, including all 17,997,000 comparisons, 528 flags and the five highest-scoring pairs. The dashboard retains previous contributors. Eight names represent two successive groups of four helpers.*

![Coordinator replacement observed by kubectl](docs/screenshots/coordinator-restart.png)

*The replacement coordinator became Ready at age five seconds. Its SQLite volume retained prior jobs.*

## Run locally

From the repository root with Python 3.12 installed, run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python coordinator.py
```

Start `.venv/bin/python helper.py` in each additional terminal. Open the [dashboard](http://localhost:8000) or use the API.

```bash
curl -s http://localhost:8000/jobs -H 'Content-Type: application/json' \
  -d '{"seed":1,"reports":60}'
curl -s http://localhost:8000/jobs/JOB_ID
```

Replace `JOB_ID` with the returned ID. Expect 1,770 comparisons, six flags and a best score of 755. Run `python -m unittest -v test_checker` for card and boundary tests and `python test_local.py` for the loopback benchmark and process recovery tests.

## Run with Docker

```bash
image=majidfarooq/pdc-a3-fa23-bcs-045:v1
docker network create pdc
docker run -d --name checker --network pdc -p 127.0.0.1:8000:8000 \
  -v checker-data:/data "$image" python coordinator.py
docker run -d --name helper --network pdc \
  -e COORDINATOR_URL=http://checker:8000 "$image" python helper.py
```

## Deploy on k3s

Use the [k3s installation guide](https://docs.k3s.io/quick-start) with two hosts in the same VPC. Set `--node-name` to `pdc-fa23-bcs-045-master` on the server and `pdc-fa23-bcs-045-worker` on the agent. Join over the private network. Keep local-path storage and ServiceLB enabled. The server certificate needs the Elastic IP as a TLS SAN for external grading.

From the repository on the master, run

```bash
sudo k3s kubectl apply -f k8s/checker.yaml
sudo k3s kubectl -n pdc rollout status deployment/coordinator
sudo k3s kubectl -n pdc rollout status deployment/helper
sudo k3s kubectl get nodes,pods,pvc,svc -n pdc -o wide
```

The dashboard listens on port 8000. Helpers use `http://checker:8000`. Restrict SSH and dashboard ingress to the operator's IP. For each image change, build and test a fresh tag, publish it, and update both pinned tag and digest references in [the manifest](k8s/checker.yaml).

## Limits

The single master hosts the control plane, coordinator and local volume. Pod replacement preserves the database, but loss of the master interrupts coordination and disk failure can destroy progress. The service has no application-level authentication. It assumes trusted helpers and network access controls. Comparisons grow quadratically with report count, and each helper needs memory for the entire corpus. A high similarity score is a prompt for human review.
