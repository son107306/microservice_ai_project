"""Exercise Mock job recovery and replay in an isolated queue in the local Compose stack."""

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen
from uuid import UUID, uuid4


TASK_NAME = "worker.tasks.process_quiz_generation"
RUN_LABEL = "project1.week10.recovery"
DEFAULT_DOCUMENT = "a76c1de3-11eb-4fb5-93da-a05df24a15fc"

PAUSE_AT_MOCK = '''
from celery import current_task
from worker.tasks import MultiLLMAdapter, celery_app
import sys
import time

def wait_at_mock(self, text, num_questions):
    request = current_task.request
    print(f"WEEK10_PAUSED|{request.id}|{request.args[0]}", flush=True)
    time.sleep(180)
    raise RuntimeError("Recovery drill hold expired")

MultiLLMAdapter._generate_mock = wait_at_mock
celery_app.worker_main(sys.argv[1:])
'''

SUBMIT_MOCK = '''
import json
import sys
from main import celery_app, create_job
from shared.database import SessionLocal

celery_app.conf.task_default_queue = sys.argv[1]
with SessionLocal() as db:
    result = create_job(document_id=sys.argv[2], provider="mock", model_name="mock-llm",
                        question_count=5, difficulty="progressive", focus_topics=None,
                        custom_prompt=None, db=db, current_user=None)
print("WEEK10_PAYLOAD=" + json.dumps(result))
'''

REPLAY = '''
import json
import sys
from main import celery_app

task = celery_app.send_task(sys.argv[3], args=[sys.argv[2]], queue=sys.argv[1])
print("WEEK10_PAYLOAD=" + json.dumps({"task_id": task.id}))
'''

CHECK_ROWS = '''
import json
import sys
from uuid import UUID
from shared.database import SessionLocal
from shared.models import Quiz, Question

with SessionLocal() as db:
    records = db.query(Quiz).filter_by(job_id=UUID(sys.argv[1])).all()
    quiz_ids = [record.id for record in records]
    data = {"quiz_ids": [str(value) for value in quiz_ids],
            "question_count": db.query(Question).filter(Question.quiz_id.in_(quiz_ids)).count()}
print("WEEK10_PAYLOAD=" + json.dumps(data))
'''


def docker(*args, timeout=45, check=True):
    result = subprocess.run(
        ["docker", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout
    )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(detail or f"Docker returned exit code {result.returncode}")
    return result


def container_code(source):
    encoded = base64.b64encode(source.encode("utf-8")).decode("ascii")
    return f"import base64; exec(base64.b64decode('{encoded}'))"


def job_service(source, *args):
    result = docker("compose", "exec", "-T", "job-service", "python", "-c", container_code(source), *args)
    prefix = "WEEK10_PAYLOAD="
    for line in result.stdout.splitlines():
        if line.startswith(prefix):
            return json.loads(line.removeprefix(prefix))
    raise RuntimeError("The Job Service check did not return a result")


def http_json(port, path):
    with urlopen(f"http://127.0.0.1:{port}/api/v1/{path}", timeout=5) as response:
        return json.load(response)


def wait_for(description, check, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.7)
    raise RuntimeError(f"Timeout waiting for {description}")


def start_worker(name, queue, hold_mock=False):
    worker_args = ["worker", "--loglevel=INFO", "--concurrency=2", "-Q", queue]
    entry = ["python", "-u", "-c", container_code(PAUSE_AT_MOCK)] if hold_mock else ["celery", "-A", "worker.tasks"]
    docker("compose", "run", "-d", "--rm", "--no-deps", "-T", "--name", name,
           "--label", f"{RUN_LABEL}={queue}", "worker-service", *entry, *worker_args)


def queue_state(queue):
    result = docker("compose", "exec", "-T", "rabbitmq", "rabbitmqctl", "-q", "list_queues",
                    "name", "messages_ready", "messages_unacknowledged", timeout=20)
    for line in result.stdout.splitlines():
        columns = line.split()
        if len(columns) == 3 and columns[0] == queue:
            return {"ready": int(columns[1]), "unacknowledged": int(columns[2])}
    return None


def worker_log(name, pattern):
    result = docker("logs", "--tail", "100", name, timeout=10)
    return next((line.strip() for line in (result.stdout + "\n" + result.stderr).splitlines()
                 if pattern(line)), None)


def wait_for_success(name, task_id):
    return wait_for(f"Celery task {task_id} to succeed", lambda: worker_log(
        name, lambda line: f"[{task_id}] succeeded" in line))


def completed_job(job_id):
    status = http_json(8002, f"jobs/{job_id}")
    if status["status"] == "failed":
        raise RuntimeError("The Mock job failed. Check the Job status and the quality report")
    return status if status["status"] == "completed" else None


def verify_counts(job_id, quiz_id):
    counts = job_service(CHECK_ROWS, job_id)
    if counts["quiz_ids"] != [quiz_id] or counts["question_count"] != 5:
        raise RuntimeError(f"Unexpected database counts: {counts}")
    return counts


def verify_recovery(report, document_id, worker_a, worker_b, queue):
    http_json(8001, f"documents/{document_id}")
    start_worker(worker_a, queue, hold_mock=True)
    job_id = job_service(SUBMIT_MOCK, queue, document_id)["job_id"]
    report["job_id"] = job_id
    print(f"Mock job: {job_id}", flush=True)

    marker = wait_for("the first worker to reach Mock generation", lambda: worker_log(
        worker_a, lambda line: "WEEK10_PAUSED|" in line and line.endswith(f"|{job_id}")))
    task_id = marker.split("WEEK10_PAUSED|", 1)[1].split("|", 1)[0]
    report["task_id"] = task_id
    status = http_json(8002, f"jobs/{job_id}")
    if status["status"] != "processing":
        raise RuntimeError(f"Expected processing, got {status['status']}")
    before = queue_state(queue)
    if before != {"ready": 0, "unacknowledged": 1}:
        raise RuntimeError(f"Expected one unacknowledged message, got {before}")
    report["before_kill"] = {"job_status": "processing", **before}
    print("Before kill: processing, ready=0, unacknowledged=1", flush=True)

    docker("kill", "--signal", "KILL", worker_a)
    expected = {"ready": 1, "unacknowledged": 0}
    wait_for("RabbitMQ to requeue the same task", lambda: queue_state(queue) == expected, timeout=30)
    report["after_kill"] = expected
    print("After kill: ready=1, unacknowledged=0", flush=True)

    start_worker(worker_b, queue)
    report["recovered_task_log"] = wait_for_success(worker_b, task_id)
    completed = wait_for("the same Job to complete", lambda: completed_job(job_id))
    quiz_id = completed["quiz_id"]
    quiz = http_json(8001, f"quizzes/{quiz_id}")
    if quiz["job_id"] != job_id or len(quiz["questions"]) != 5:
        raise RuntimeError("Core Service did not return the expected five-question quiz")
    report["recovered"] = {"status": "completed", "quiz_id": quiz_id, **verify_counts(job_id, quiz_id)}
    print(f"Recovered: completed, quiz_id={quiz_id}, questions=5", flush=True)

    replay = job_service(REPLAY, queue, job_id, TASK_NAME)["task_id"]
    report["replay_task_id"] = replay
    report["replay_task_log"] = wait_for_success(worker_b, replay)
    final = http_json(8002, f"jobs/{job_id}")
    if final["status"] != "completed" or final.get("quiz_id") != quiz_id:
        raise RuntimeError("Replaying the Job changed its completed result")
    report["after_replay"] = verify_counts(job_id, quiz_id)
    print("Replay: same quiz_id, 1 quiz and 5 question rows", flush=True)


def cleanup(queue, worker_names, report):
    errors = []
    for name in worker_names:
        result = docker("inspect", "--format", f'{{{{index .Config.Labels "{RUN_LABEL}"}}}}', name, check=False)
        if result.returncode == 0 and result.stdout.strip() == queue:
            removed = docker("rm", "-f", name, check=False)
            if removed.returncode:
                errors.append(f"Could not remove temporary container {name}")
    if queue_state(queue) is not None:
        removed = docker("compose", "exec", "-T", "rabbitmq", "rabbitmqctl", "-q", "delete_queue",
                         queue, "--if-empty", "--if-unused", check=False)
        if removed.returncode:
            errors.append(f"Temporary queue was retained: {queue}")
    report["cleanup_warnings"] = errors
    for error in errors:
        print(error, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", type=UUID, default=DEFAULT_DOCUMENT)
    args = parser.parse_args()
    if not Path("docker-compose.yml").is_file():
        parser.error("Run this script from the root of microservice-project")

    queue = f"week10-recovery-{uuid4().hex[:12]}"
    workers = (f"{queue}-a", f"{queue}-b")
    evidence_dir = Path("test_outputs") / "week10"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    evidence = evidence_dir / f"{queue}.json"
    report = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "queue": queue,
              "document_id": str(args.document_id), "status": "failed"}
    try:
        verify_recovery(report, str(args.document_id), *workers, queue)
        report["status"] = "passed"
        print("Recovery check: PASS", flush=True)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
        print(f"Check failed: {exc}", flush=True)
    finally:
        try:
            cleanup(queue, workers, report)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            report["cleanup_warnings"] = [str(exc)]
            print(f"Cleanup check: {exc}", flush=True)
        evidence.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Evidence: {evidence.resolve()}", flush=True)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
