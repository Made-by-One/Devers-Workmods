"""Qt network adapter for the registry.

``registry.py`` stays free of Qt; this module turns an HTTP fetch into a Qt
signal so widgets can consume it without blocking the event loop.
"""

from __future__ import annotations

import json

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply

from workmods.registry import Registry
from workmods.config import CONFIG_DIR
from workmods.registry_cache import RegistryCache


class RegistryStore(QObject):
    """Shared, cached registry used by the catalog and the author studio."""

    loaded = pyqtSignal(object)  # Registry
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._nam = QNetworkAccessManager(self)
        self._registry: Registry | None = None
        self._pending = False
        self._cache = RegistryCache(CONFIG_DIR / "registry-cache")
        self._url = ""
        self.stale = False

    @property
    def registry(self) -> Registry | None:
        return self._registry

    @property
    def is_loading(self) -> bool:
        return self._pending

    def refresh(self, url: str) -> None:
        if not url:
            self.failed.emit("Registry URL is not configured.")
            return
        if self._pending:
            return
        if url != self._url:
            self._registry = None
            self._url = url
        self._pending = True
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"Workmods-Client")
        request.setTransferTimeout(20000)
        reply = self._nam.get(request)
        reply.finished.connect(lambda: self._on_finished(reply))

    def _on_finished(self, reply: QNetworkReply) -> None:
        self._pending = False
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self._fallback(reply.errorString())
                return
            raw = bytes(reply.readAll()).decode("utf-8", errors="replace")
            try:
                payload = json.loads(raw)
            except ValueError as exc:
                self._fallback(f"Invalid registry JSON: {exc}")
                return
            try:
                self._registry = self._cache.parse(payload)
            except (ValueError, TypeError, AttributeError) as exc:
                self._fallback(str(exc))
                return
            self.stale = False
            try:
                self._cache.save(self._url, payload)
            except OSError:
                pass
            self.loaded.emit(self._registry)
        finally:
            reply.deleteLater()

    def _fallback(self, message: str) -> None:
        if self._registry is None:
            self._registry = self._cache.load(self._url)
        self.stale = self._registry is not None
        if self._registry is not None:
            self.loaded.emit(self._registry)
        self.failed.emit(message)


__all__ = ["RegistryStore"]
