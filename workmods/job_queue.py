"""Sequential operations with cooperative cancellation between jobs."""
from dataclasses import dataclass
from threading import Event


@dataclass
class JobResult:
    name: str
    status: str
    error: str = ""


class JobQueue:
    def __init__(self, jobs):
        self.jobs = list(jobs)
        self.cancelled = Event()
        self.results = []

    def cancel(self):
        self.cancelled.set()

    def run(self, notify=lambda index, result: None):
        self.results = []
        for index, (name, action, args) in enumerate(self.jobs):
            if self.cancelled.is_set():
                result = JobResult(name, "cancelled")
            else:
                notify(index, JobResult(name, "running"))
                try:
                    action(*args)
                    result = JobResult(name, "completed")
                except Exception as exc:
                    result = JobResult(name, "failed", str(exc))
            self.results.append(result)
            notify(index, result)
        return self.results
