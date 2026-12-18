"""Application entry point."""

from __future__ import annotations

import sys
import traceback

from PyQt6.QtWidgets import QApplication

from workmods.config import APP_NAME, APP_VERSION, WorkmodsConfig
from workmods.ui.main_window import MainWindow
from workmods.ui.theme import APP_STYLESHEET


def _excepthook(exc_type, exc_value, exc_tb) -> None:
    traceback.print_exception(exc_type, exc_value, exc_tb)
    sys.__excepthook__(exc_type, exc_value, exc_tb)


def main(argv: list[str] | None = None) -> int:
    sys.excepthook = _excepthook
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(APP_STYLESHEET)

    from workmods.game_lock import valid_id
    args = app.arguments()[1:]
    if args[:1] == ["--apply-profile"]:
        if len(args) != 3 or not valid_id(args[1]):
            return 2
        from workmods.bridge import apply_profile
        from workmods.config import CONFIG_DIR
        from workmods.profiles import ModProfileStore, ProfileError
        from workmods.storage import StorageError
        try:
            store = ModProfileStore(CONFIG_DIR / "profiles.json")
            store.load()
            apply_profile(WorkmodsConfig.load(), args[1], store, args[2])
            return 0
        except (ValueError, OSError, StorageError, ProfileError):
            return 1
    config = WorkmodsConfig.load()
    game = args[1] if len(args) == 2 and args[0] == "--game" else None
    if valid_id(game):
        config.ensure_game(game)
        config.active_game_id = game
        config.save()
    window = MainWindow(config)
    if valid_id(game):
        for tab in (window.tab_installed, window.tab_catalog):
            tab.game_filter.setCurrentIndex(max(0, tab.game_filter.findData(game)))
        window.tabs.setCurrentWidget(window.tab_installed)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
