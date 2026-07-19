"""
Tiny background-job manager.

Each job gets a folder under DATA_DIR/jobs/<job_id>/ containing the uploaded
inputs, any result files, and a job.json with status + progress. State lives on
disk, so the user can close the tab and come back — results survive as long as
the server (and its disk) does. Work runs on a daemon thread; no queue/broker
needed at this scale.
"""
import json
import threading
import traceback
import uuid
from datetime import datetime, timezone

from django.conf import settings

JOBS_DIR = settings.DATA_DIR / "jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()


def _job_file(job_id):
    return JOBS_DIR / job_id / "job.json"


def _write(job_id, state):
    with _lock:
        _job_file(job_id).write_text(json.dumps(state, indent=2), encoding="utf-8")


def get_job(job_id):
    path = _job_file(job_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def job_dir(job_id):
    return JOBS_DIR / job_id


def update_progress(job_id, done, total, message=""):
    state = get_job(job_id)
    if state:
        state.update(progress_done=done, progress_total=total, message=message)
        _write(job_id, state)


def create_job(kind):
    job_id = uuid.uuid4().hex[:12]
    (JOBS_DIR / job_id / "inputs").mkdir(parents=True, exist_ok=True)
    _write(job_id, {
        "id": job_id,
        "kind": kind,
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "progress_done": 0,
        "progress_total": 0,
        "message": "queued",
        "result": None,
        "error": None,
    })
    return job_id


def run_job(job_id, target):
    """Run target(job_id) on a daemon thread, tracking status in job.json."""
    def _runner():
        state = get_job(job_id)
        state.update(status="running", message="processing")
        _write(job_id, state)
        try:
            result = target(job_id)
            state = get_job(job_id)
            state.update(status="done", message="complete", result=result)
        except Exception as exc:  # surface failures to the UI, never crash silently
            traceback.print_exc()
            state = get_job(job_id)
            state.update(status="error", error=f"{type(exc).__name__}: {exc}")
        _write(job_id, state)

    threading.Thread(target=_runner, daemon=True).start()
