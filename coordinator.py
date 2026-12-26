"""Single coordinator. Set DB_PATH to a file on the persistent volume."""
import json
import os
import sqlite3
import threading
import time
import uuid

from flask import Flask, abort, request, send_file

app = Flask(__name__, static_folder=None)
lock = threading.Lock()
db = sqlite3.connect(os.getenv("DB_PATH", "checker.sqlite"), check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=FULL;
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS jobs (
        job_id TEXT PRIMARY KEY, seed INTEGER NOT NULL, reports INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tasks (
        task_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs,
        start INTEGER NOT NULL, stop INTEGER NOT NULL,
        assigned_at REAL, result TEXT, pod TEXT, node TEXT
    );
    CREATE INDEX IF NOT EXISTS pending ON tasks(task_id) WHERE result IS NULL;
    CREATE INDEX IF NOT EXISTS by_job ON tasks(job_id);
""")


@app.get("/")
def dashboard():
    return send_file("student_kit/dashboard.html")


@app.get("/whoami")
def whoami():
    return {"student_id": "FA23-BCS-045"}


@app.post("/jobs")
def submit():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    seed, n = data.get("seed"), data.get("reports")
    if type(seed) is not int or type(n) is not int or n < 0:
        abort(400)
    pairs = n * (n - 1) // 2
    if not -(2**63) <= seed < 2**63 or pairs >= 2**63:
        abort(400)
    count = max(20, min(200, n // 20))
    job = uuid.uuid4().hex
    with lock, db:
        db.execute("INSERT INTO jobs VALUES (?, ?, ?)", (job, seed, n))
        db.executemany("INSERT INTO tasks(job_id, start, stop) VALUES (?, ?, ?)",
                       ((job, pairs*k//count, pairs*(k+1)//count) for k in range(count)))
    return {"job_id": job}


@app.post("/next")
def next_task():
    with lock, db:
        now = time.time()
        task = db.execute("""
            SELECT task_id, job_id, seed, reports, start, stop
            FROM tasks JOIN jobs USING(job_id)
            WHERE result IS NULL AND (assigned_at IS NULL OR assigned_at <= ?)
            ORDER BY task_id LIMIT 1
        """, (now - 20,)).fetchone()
        if task is None:
            return {}
        db.execute("UPDATE tasks SET assigned_at=? WHERE task_id=?", (now, task["task_id"]))
        return dict(task)


@app.post("/finish")
def finish():
    data = request.get_json()
    if not isinstance(data, dict) or type(data.get("task_id")) is not int:
        abort(400)
    result = data.get("result")
    if not isinstance(result, dict) or not all(
        isinstance(data.get(key), str) and data[key] for key in ("pod", "node")
    ):
        abort(400)
    with lock, db:
        task = db.execute("SELECT * FROM tasks WHERE task_id=? AND job_id=?",
                          (data["task_id"], data.get("job_id"))).fetchone()
        if task is None:
            abort(404)
        if task["result"] is not None:
            return {"accepted": False}
        size = task["stop"] - task["start"]
        top = result.get("top")
        if (task["assigned_at"] is None or result.get("compared") != size
                or type(result.get("flagged")) is not int or not 0 <= result["flagged"] <= size
                or not isinstance(top, list) or len(top) != min(5, size)
                or any(not isinstance(p, list) or len(p) != 3
                       or not all(type(x) is int for x in p) for p in top)):
            abort(400)
        # A late helper can still win, even if another has been assigned.
        db.execute("""UPDATE tasks SET result=?, pod=?, node=?
                      WHERE task_id=? AND result IS NULL""",
                   (json.dumps(result), data["pod"], data["node"], data["task_id"]))
    return {"accepted": True}


@app.get("/jobs/<job>")
def progress(job):
    with lock:
        tasks = db.execute("SELECT result, pod, node FROM tasks WHERE job_id=? ORDER BY task_id",
                           (job,)).fetchall()
    if not tasks:
        abort(404)
    # Derive totals from committed answers so counters cannot drift after a crash.
    helpers = {}
    done = 0
    for task in tasks:
        if task["result"] is not None:
            done += 1
            helper = helpers.setdefault(task["pod"], {"node": task["node"], "tasks": 0})
            helper["tasks"] += 1
    result = None
    if done == len(tasks):
        answers = [json.loads(t["result"]) for t in tasks]
        top = [p for answer in answers for p in answer["top"]]
        top.sort(key=lambda p: (-p[2], p[0], p[1]))
        result = {"compared": sum(a["compared"] for a in answers),
                  "flagged": sum(a["flagged"] for a in answers), "top": top[:5]}
    return {"status": "done" if result else "running", "tasks_done": done,
            "tasks_total": len(tasks), "helpers": helpers, "result": result}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
