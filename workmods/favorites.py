"""Local favorites keyed by registry, game and mod identity."""
import json
import os
from pathlib import Path
import tempfile


class Favorites:
    def __init__(self, path):
        self.path = Path(path)
        self.items = set()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                self.items = {tuple(row) for row in data if isinstance(row, list)
                              and len(row) == 3 and all(isinstance(x, str) for x in row)}
        except (OSError, ValueError):
            pass

    def contains(self, source, game, mod):
        return (source, game, mod) in self.items

    def toggle(self, source, game, mod):
        key = (source, game, mod)
        updated = self.items.copy()
        if key in updated:
            updated.remove(key)
        else:
            updated.add(key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=self.path.parent, delete=False) as handle:
                name = handle.name
                json.dump(sorted(updated), handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)
        self.items = updated
        return key in updated
