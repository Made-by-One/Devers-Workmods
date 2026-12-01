from workmods.job_queue import JobQueue


def test_order_and_failure_isolation():
    seen = []
    def fail():
        raise ValueError("broken")
    queue = JobQueue([("first", seen.append, (1,)), ("bad", fail, ()),
                      ("last", seen.append, (2,))])
    assert [r.status for r in queue.run()] == ["completed", "failed", "completed"]
    assert seen == [1, 2]
    assert queue.results[1].error == "broken"


def test_cancel_after_current():
    seen = []
    def first():
        seen.append(1)
        queue.cancel()
    queue = JobQueue([("first", first, ()), ("next", seen.append, (2,))])
    assert [r.status for r in queue.run()] == ["completed", "cancelled"]
    assert seen == [1]


def test_notifications():
    events = []
    queue = JobQueue([("one", lambda: None, ())])
    queue.run(lambda i, r: events.append((i, r.status)))
    assert events == [(0, "running"), (0, "completed")]
