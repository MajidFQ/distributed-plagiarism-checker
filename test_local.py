"""Run with python test_local.py. Uses isolated processes and a temporary database."""
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

import requests

from checker import compare, compare_pairs, fingerprints
from student_kit.corpus import make_reports
from test_checker import CARD

ROOT = Path(__file__).resolve().parent


def wait_for(check, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = check()
            if value:
                return value
        except requests.ConnectionError:
            pass
        time.sleep(0.05)
    raise TimeoutError(check)


def run(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    path = str(Path(directory) / "test.sqlite")
    processes = []

    def launch(*args, **env):
        process = subprocess.Popen([sys.executable, *args], cwd=ROOT,
                                   env={**os.environ, "COORDINATOR_URL": url, "DB_PATH": path, **env},
                                   stderr=log, stdout=log)
        processes.append(process)
        return process

    def stop(process):
        process.kill()
        process.wait()

    def server():
        process = launch("-c", f"from coordinator import app; app.run('127.0.0.1', {port})")
        wait_for(lambda: requests.get(url + "/whoami", timeout=2).json() ==
                 {"student_id": CARD["student_id"]}, 10)
        return process

    def workers(count):
        return [launch("helper.py", POD_NAME=f"pod{i}", NODE_NAME=f"node{i%2}")
                for i in range(count)]

    def post(route, **data):
        response = requests.post(url + route, json=data, timeout=3)
        response.raise_for_status()
        return response.json()

    def status():
        response = requests.get(url + "/jobs/" + job, timeout=3)
        response.raise_for_status()
        return response.json()

    def completed(expected):
        def finished():
            progress = status()
            return progress if progress["status"] == "done" else None

        final = wait_for(finished)
        assert final["result"] == expected, final
        assert 20 <= final["tasks_total"] == final["tasks_done"] <= 200
        assert sum(h["tasks"] for h in final["helpers"].values()) == final["tasks_done"]
        return final["helpers"]

    with tempfile.TemporaryFile() as log:
        try:
            coordinator = server()
            assert requests.get(url + "/", timeout=3).content == (ROOT / "student_kit/dashboard.html").read_bytes()
            example = CARD["examples"][3]
            for count in (1, 2, 4):
                job = post("/jobs", seed=example["seed"], reports=example["reports"])["job_id"]
                start = time.monotonic()
                pool = workers(count)
                helpers = completed(example["result"])
                print(count, "helpers, seconds", round(time.monotonic()-start, 3), helpers)
                assert len(helpers) == count
                for process in pool:
                    stop(process)

            pool = workers(4)
            for example in CARD["examples"]:
                if example["reports"] == 1500:
                    continue
                job = post("/jobs", seed=example["seed"], reports=example["reports"])["job_id"]
                print(example["reports"], "reports", completed(example["result"]))
            for process in pool:
                stop(process)

            n = 601
            prints = list(map(fingerprints, make_reports(748, n)))
            expected = compare(prints, 0, n)
            job = post("/jobs", seed=748, reports=n)["job_id"]
            assert status()["result"] is None
            task = post("/next")
            payload = dict(task_id=task["task_id"], job_id=job, pod="first", node="local",
                           result=compare_pairs(prints, task["start"], task["stop"]))
            assert post("/finish", **payload)["accepted"]
            assert not post("/finish", **payload)["accepted"]
            pool = workers(4)
            wait_for(lambda: status()["tasks_done"] >= 5)
            before = status()["tasks_done"]
            assert before < status()["tasks_total"]
            stop(coordinator)
            stop(pool[1])
            stop(pool[3])
            time.sleep(2)
            with sqlite3.connect(path) as db:
                saved = db.execute("SELECT count(*) FROM tasks WHERE job_id=? AND result IS NOT NULL",
                                   (job,)).fetchone()[0]
            coordinator = server()
            after = status()["tasks_done"]
            assert after >= saved >= before
            helpers = completed(expected)
            assert not post("/finish", **payload)["accepted"]
            print("Crash recovery, before/saved/after", before, saved, after, helpers)
            for process in pool[::2]:
                stop(process)
        except Exception:
            log.seek(0)
            print(log.read()[-1500:].decode())
            raise
        finally:
            for process in processes:
                if process.poll() is None:
                    stop(process)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(directory)
