"""Bounded local history of operation results (no executable job arguments)."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile


class JobHistory:
    def __init__(self, path, limit=500):
        self.path = Path(path)
        self.limit = max(1, limit)

    def load(self):
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(rows, list):
                return [r for r in rows if isinstance(r, dict)
                        and all(isinstance(r.get(k), str) for k in ("name", "status", "time"))][-self.limit:]
        except (OSError, ValueError):
            pass
        return []

    def append(self, results):
        stamp = datetime.now(timezone.utc).isoformat()
        rows = self.load() + [{"name": r.name, "status": r.status, "time": stamp}
                              for r in results]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=self.path.parent, delete=False) as handle:
                name = handle.name
                json.dump(rows[-self.limit:], handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)
