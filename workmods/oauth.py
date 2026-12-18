"""GitHub Device Flow. Only the public client ID ships with Workmods."""
import json
from time import monotonic
from urllib.parse import urlencode

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from workmods.config import GITHUB_CLIENT_ID, OAUTH_SCOPE


class DeviceLogin(QObject):
    auth_success = pyqtSignal(str)
    auth_failed = pyqtSignal(str)
    code_ready = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.poll)

    def start(self):
        self._post("/login/device/code", {"scope": OAUTH_SCOPE}, self._begin)

    def _post(self, path, fields, callback):
        req = QNetworkRequest(QUrl("https://github.com" + path))
        req.setRawHeader(b"Accept", b"application/json")
        req.setRawHeader(b"Content-Type", b"application/x-www-form-urlencoded")
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        req.setTransferTimeout(15000)
        body = urlencode(dict(fields, client_id=GITHUB_CLIENT_ID)).encode()
        reply = self.network.post(req, body)

        def finish():
            try:
                data = json.loads(bytes(reply.readAll()))
                if not isinstance(data, dict):
                    raise ValueError()
                callback(data)
            except (TypeError, KeyError, ValueError, OverflowError):
                self.auth_failed.emit("GitHub sign-in failed. Check connectivity and Device Flow settings.")
            finally:
                reply.deleteLater()

        reply.finished.connect(finish)

    def _begin(self, data):
        if data.get("error"):
            self.auth_failed.emit(str(data["error"]))
            return
        self.code = data["device_code"]
        self.deadline = monotonic() + int(data["expires_in"])
        self.interval = max(5, int(data.get("interval", 5)))
        self.timer.start(self.interval * 1000)
        self.code_ready.emit(data["user_code"])

    def poll(self):
        if monotonic() >= self.deadline:
            self.auth_failed.emit("Device code expired.")
            return
        self._post("/login/oauth/access_token", {
            "device_code": self.code, "grant_type": "urn:ietf:params:oauth:grant-type:device_code"
        }, self._result)

    def _result(self, data):
        if data.get("access_token"):
            self.auth_success.emit(data["access_token"])
            return
        error = data.get("error", "authorization_failed")
        if error not in ("authorization_pending", "slow_down"):
            self.auth_failed.emit(str(error))
            return
        if error == "slow_down":
            self.interval += 5
        self.timer.start(self.interval * 1000)
