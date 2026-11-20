"""Single-process, one-shot Locust benchmark for the Project 1 Job Service."""
import csv
import json
import math
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import gevent
from gevent.event import Event
from locust import HttpUser, events, task
from locust.exception import StopUser

gate = Event()
rows = []
document_id = os.environ["QUIZ_DOCUMENT_ID"]
output_dir = Path(os.environ["QUIZ_RUN_DIR"])
fields = ["job_id", "quiz_id", "http_202", "status", "post_ms", "elapsed_ms",
          "submitted_s", "observed_s", "detail"]


@events.test_start.add_listener
def prepare(environment, **kwargs):
    rows.clear()
    gate.clear()
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "jobs.csv").open("x", newline="", encoding="utf-8-sig") as stream:
        csv.DictWriter(stream, fieldnames=fields).writeheader()


@events.spawning_complete.add_listener
def release_users(**kwargs):
    gate.set()


def percentile95(samples):
    if samples:
        ordered = sorted(samples)
        return ordered[math.ceil(len(ordered) * 0.95) - 1]
    return None


def write_summary(expected):
    completed = [row for row in rows if row["status"] == "completed"]
    span = max(row["observed_s"] for row in rows) - min(row["submitted_s"] for row in rows)
    batch_s = max(row["submitted_s"] for row in rows) - min(row["submitted_s"] for row in rows)
    summary = {
        "target": expected,
        "recorded": len(rows),
        "accepted_202": sum(row["http_202"] for row in rows),
        "status_counts": dict(Counter(row["status"] for row in rows)),
        "post_p95_ms_all_attempts": percentile95([row["post_ms"] for row in rows]),
        "completed_e2e_p95_ms": percentile95([row["elapsed_ms"] for row in completed]),
        "submission_spread_s": round(batch_s, 3),
        "observation_window_s": round(span, 3),
        "completed_jobs_per_s": round(len(completed) / span, 3) if span > 0 else None,
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


class QuizUser(HttpUser):
    host = "http://localhost:8002"

    @task
    def create_one_quiz(self):
        gate.wait()
        start = perf_counter()
        row = dict(job_id="", quiz_id="", http_202=0, status="client_error", post_ms=0,
                   elapsed_ms=0, submitted_s=start, observed_s=start, detail="")
        try:
            with self.client.post(
                "/api/v1/jobs", name="POST create job", timeout=15, catch_response=True,
                params={"document_id": document_id, "provider": "mock",
                        "model_name": "mock-llm", "question_count": 5},
            ) as response:
                row["post_ms"] = round((perf_counter() - start) * 1000, 2)
                row["http_202"] = int(response.status_code == 202)
                if not row["http_202"]:
                    row.update(status="post_error", detail=f"HTTP {response.status_code}")
                    response.failure(row["detail"])
                else:
                    row["job_id"] = response.json()["job_id"]
            if row["job_id"]:
                self.observe(row, start + 120)
        except (ValueError, KeyError, TypeError) as error:
            row.update(status="invalid_response", detail=str(error))
        except Exception as error:
            row.update(status="client_error", detail=str(error))
        finally:
            row["observed_s"] = perf_counter()
            row["elapsed_ms"] = round((row["observed_s"] - start) * 1000, 2)
            rows.append(row)
            with (output_dir / "jobs.csv").open("a", newline="", encoding="utf-8-sig") as stream:
                csv.DictWriter(stream, fieldnames=fields).writerow(row)
            expected = self.environment.parsed_options.num_users
            if len(rows) == expected:
                write_summary(expected)
                gevent.spawn_later(0.1, self.environment.runner.quit)
        raise StopUser()

    def observe(self, row, deadline):
        row["status"] = "unresolved"
        while perf_counter() < deadline:
            with self.client.get(
                f"/api/v1/jobs/{row['job_id']}", name="GET job status",
                timeout=5, catch_response=True,
            ) as response:
                if response.status_code == 200:
                    job = response.json()
                    status = job["status"]
                    if status == "completed":
                        if job.get("quiz_id"):
                            row.update(status=status, quiz_id=job["quiz_id"], detail="")
                        else:
                            row.update(status="invalid_response", detail="completed without quiz_id")
                            response.failure(row["detail"])
                        return
                    if status == "failed":
                        row.update(status=status, detail=job.get("error_message") or "")
                        return
                else:
                    row["detail"] = f"Polling HTTP {response.status_code}"
            gevent.sleep(0.5)
