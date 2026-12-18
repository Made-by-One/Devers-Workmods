import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton
from workmods.ui.installed_tab import InstalledTab, ModJobs
from workmods.ui.catalog_tab import CatalogTab


def test_qt_smoke():
    app = QApplication.instance() or QApplication([])
    button = QPushButton("Workmods")
    assert button.text() == "Workmods"
    assert InstalledTab is not None
    assert CatalogTab is not None
    button.close()
    app.processEvents()


def test_operation_worker():
    app = QApplication.instance() or QApplication([])
    completed = []
    worker = ModJobs([("test", completed.append, ("done",))])
    worker.start()
    assert worker.wait(5000)
    assert completed == ["done"]
    assert worker.queue.results[0].status == "completed"
    app.processEvents()


def test_device_flow_backoff_and_completion():
    from workmods.oauth import DeviceLogin
    app = QApplication.instance() or QApplication([])
    login = DeviceLogin(app)
    codes, tokens = [], []
    login.code_ready.connect(codes.append)
    login.auth_success.connect(tokens.append)
    login._begin({"user_code": "TEST", "device_code": "sample", "expires_in": 900, "interval": 5})
    login.timer.stop()
    assert codes == ["TEST"]
    login._result({"error": "slow_down"})
    assert login.timer.interval() == 10000
    login.timer.stop()
    login._result({"access_token": "fixture"})
    assert tokens == ["fixture"]
    login.deleteLater()
