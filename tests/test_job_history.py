from workmods.job_history import JobHistory
from workmods.job_queue import JobResult


def test_persistence_and_limit(tmp_path):
    path = tmp_path / "history.json"
    history = JobHistory(path, limit=2)
    history.append([JobResult("a", "completed"), JobResult("b", "failed", "secret")])
    history.append([JobResult("c", "cancelled")])
    rows = JobHistory(path).load()
    assert [r["name"] for r in rows] == ["b", "c"]
    assert "secret" not in path.read_text()


def test_corrupt_history(tmp_path):
    path = tmp_path / "history.json"
    path.write_text("{bad")
    history = JobHistory(path)
    assert history.load() == []
    history.append([JobResult("a", "completed")])
    assert history.load()[0]["status"] == "completed"
