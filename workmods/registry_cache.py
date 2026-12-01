"""Persistent last-known-good registry snapshots, isolated by source URL."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from workmods.registry import Registry


class RegistryCache:
    def __init__(self, directory):
        self.directory = Path(directory)

    def path(self, url):
        return self.directory / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json")

    @staticmethod
    def parse(payload):
        if not isinstance(payload, (dict, list)):
            raise ValueError("Invalid registry")
        if isinstance(payload, dict) and not isinstance(payload.get("mods"), list):
            raise ValueError("Registry must contain a mods list")
        return Registry.from_payload(payload)

    def save(self, url, payload):
        self.parse(payload)
        self.directory.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=self.directory, delete=False) as handle:
                name = handle.name
                json.dump(payload, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path(url))
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)

    def load(self, url):
        try:
            return self.parse(json.loads(self.path(url).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, AttributeError):
            return None
