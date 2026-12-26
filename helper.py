"""Polling worker for the plagiarism checker."""
import os
import socket
import time

import requests

from checker import compare_pairs, fingerprints
from student_kit.corpus import make_reports

URL = os.getenv("COORDINATOR_URL", "http://localhost:8000").rstrip("/")
POD = os.getenv("POD_NAME", f"{socket.gethostname()}-{os.getpid()}")
NODE = os.getenv("NODE_NAME", socket.gethostname())


def ask(path, data):
    while True:
        try:
            response = requests.post(URL + path, json=data, timeout=5)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            print(f"{path}: {error}", flush=True)
            time.sleep(1)


def main():
    job = None
    while True:
        task = ask("/next", {})
        if not task:
            time.sleep(1)
            continue
        if task["job_id"] != job:
            job = task["job_id"]
            prints = [fingerprints(r) for r in make_reports(task["seed"], task["reports"])]
        result = compare_pairs(prints, task["start"], task["stop"])
        ask("/finish", {"task_id": task["task_id"], "job_id": job,
                        "pod": POD, "node": NODE, "result": result})


if __name__ == "__main__":
    main()
