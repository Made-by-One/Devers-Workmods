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
