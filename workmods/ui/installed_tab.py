"""Installed tab: everything Workmods has put on disk, grouped by game."""

from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from workmods.config import CONFIG_DIR, WorkmodsConfig
from workmods.i18n import Localization
from workmods.models import InstalledMod
from workmods.mod_updates import find_updates
from workmods.local_import import import_zip
from workmods.job_queue import JobQueue
from workmods.job_history import JobHistory
from workmods.mod_transactions import update_mod, rollback_mod, recover_missing_mod
from workmods.net import RegistryStore
from workmods.bridge import apply_profile, publish
from workmods.game_lock import valid_id
from workmods.profiles import ModProfileStore, ProfileError
from workmods.registry import ALL_GAMES
from workmods.storage import (
    StorageError,
    disable_mod,
    disabled_root,
    enable_mod,
    scan_disabled_mods,
    scan_installed_mods,
    uninstall_mod,
)
from workmods.ui.common import populate_game_filter, selected_game_id
from workmods.ui.theme import load_icon
from workmods.ui.widgets import CoverLabel, ModRow, initial_pixmap
from workmods.utils import open_folder


class ModJobs(QThread):
    progress = pyqtSignal(int, object)

    def __init__(self, jobs):
        super().__init__()
        self.queue = JobQueue(jobs)
        self.errors = []

    def run(self):
        results = self.queue.run(lambda index, result: self.progress.emit(index, result))
        self.errors = [f"{r.name}: {r.error}" for r in results if r.status == "failed"]


class InstalledTab(QWidget):
    mods_changed = pyqtSignal(str)

    def __init__(
        self,
        config: WorkmodsConfig,
        loc: Localization,
        store: RegistryStore,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.loc = loc
        self.store = store
        self._rows: dict[str, tuple[InstalledMod, Path]] = {}
        self._profile_store = ModProfileStore(CONFIG_DIR / "profiles.json")
        try:
            if self._profile_store.path and self._profile_store.path.exists():
                self._profile_store.load()
        except ProfileError:
            self._profile_store = ModProfileStore(CONFIG_DIR / "profiles.json")
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.section = QLabel(self.loc.t("installed_mods", "INSTALLED MODS"))
        self.section.setObjectName("sectionTitle")

        self.game_filter = QComboBox()
        self.game_filter.setMinimumWidth(190)
        self.game_filter.currentIndexChanged.connect(self.scan)

        btn_refresh = QPushButton(load_icon("refresh"), self.loc.t("refresh", "REFRESH"))
        btn_refresh.clicked.connect(self.scan)

        top.addWidget(self.section)
        top.addStretch()
        top.addWidget(self.game_filter)
        top.addWidget(btn_refresh)
        btn_updates = QPushButton(self.loc.t("mod_updates", "UPDATES"))
        btn_updates.clicked.connect(self._update_all)
        top.addWidget(btn_updates)
        btn_import_zip = QPushButton(self.loc.t("import_zip", "IMPORT ZIP"))
        btn_import_zip.clicked.connect(self._import_zip)
        top.addWidget(btn_import_zip)
        btn_history = QPushButton(self.loc.t("job_history", "HISTORY"))
        btn_history.clicked.connect(self._show_job_history)
        top.addWidget(btn_history)
        btn_recover = QPushButton(self.loc.t("mod_recover", "RECOVER"))
        btn_recover.clicked.connect(self._recover_backup)
        top.addWidget(btn_recover)
        layout.addLayout(top)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(8)
        profile_label = QLabel(self.loc.t("mod_profile", "MOD PROFILE"))
        profile_label.setObjectName("sectionTitle")
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(190)
        self.btn_profile_save = QPushButton(
            load_icon("edit"), self.loc.t("save_profile", "SAVE")
        )
        self.btn_profile_save.clicked.connect(self._save_profile)
        self.btn_profile_apply = QPushButton(
            load_icon("refresh"), self.loc.t("apply_profile", "APPLY")
        )
        self.btn_profile_apply.clicked.connect(self._apply_profile)
        self.btn_profile_preset = QPushButton(
            load_icon("settings"), self.loc.t("settings_preset", "PRESET")
        )
        self.btn_profile_preset.clicked.connect(self._edit_preset)
        self.btn_profile_export = QPushButton(
            load_icon("folder"), self.loc.t("export_profile", "EXPORT")
        )
        self.btn_profile_export.clicked.connect(self._export_profile)
        self.btn_profile_import = QPushButton(
            load_icon("folder"), self.loc.t("import_profile", "IMPORT")
        )
        self.btn_profile_import.clicked.connect(self._import_profile)
        profile_row.addWidget(profile_label)
        profile_row.addWidget(self.profile_combo)
        profile_row.addWidget(self.btn_profile_save)
        profile_row.addWidget(self.btn_profile_apply)
        profile_row.addWidget(self.btn_profile_preset)
        profile_row.addWidget(self.btn_profile_export)
        profile_row.addWidget(self.btn_profile_import)
        profile_row.addStretch()
        layout.addLayout(profile_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(14)
        splitter.setChildrenCollapsible(False)

        self.list = QListWidget()
        self.list.setSpacing(0)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._on_select)
        self.list.setMinimumWidth(300)
        splitter.addWidget(self.list)

        self.detail = QFrame()
        self.detail.setObjectName("detailPanel")
        detail_layout = QVBoxLayout(self.detail)
        detail_layout.setContentsMargins(24, 24, 24, 24)
        detail_layout.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(16)
        self.detail_icon = CoverLabel(radius=16, placeholder="")
        self.detail_icon.setFixedSize(84, 84)
        header.addWidget(self.detail_icon, 0, Qt.AlignmentFlag.AlignTop)

        heading = QVBoxLayout()
        heading.setSpacing(4)
        self.detail_game = QLabel()
        self.detail_game.setObjectName("sectionTitle")
        self.detail_title = QLabel()
        self.detail_title.setObjectName("panelTitle")
        self.detail_meta = QLabel()
        self.detail_meta.setObjectName("meta")
        heading.addWidget(self.detail_game)
        heading.addWidget(self.detail_title)
        heading.addWidget(self.detail_meta)
        heading.addStretch()
        header.addLayout(heading, 1)

        self.detail_badge = QLabel(self.loc.t("badge_installed", "Installed").upper())
        self.detail_badge.setObjectName("chipAccent")
        header.addWidget(self.detail_badge, 0, Qt.AlignmentFlag.AlignTop)
        detail_layout.addLayout(header)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        detail_layout.addWidget(divider)

        self.description_label = QLabel(self.loc.t("description", "Description:").rstrip(":"))
        self.description_label.setObjectName("sectionTitle")
        self.detail_description = QLabel()
        self.detail_description.setObjectName("bodyText")
        self.detail_description.setWordWrap(True)
        detail_layout.addWidget(self.description_label)
        detail_layout.addWidget(self.detail_description)
        detail_layout.addSpacing(4)

        self.package_label = QLabel(self.loc.t("section_package", "PACKAGE"))
        self.package_label.setObjectName("sectionTitle")
        self.detail_path = QLabel()
        self.detail_path.setObjectName("dim")
        self.detail_path.setWordWrap(True)
        self.detail_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.package_label)
        detail_layout.addWidget(self.detail_path)
        self.detail_entry = QLabel()
        self.detail_entry.setObjectName("dim")
        detail_layout.addWidget(self.detail_entry)

        self.detail_hint = QLabel()
        self.detail_hint.setObjectName("emptyState")
        self.detail_hint.setWordWrap(True)
        detail_layout.addWidget(self.detail_hint)
        detail_layout.addStretch()

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.btn_open = QPushButton(load_icon("folder"), self.loc.t("open_folder", "OPEN FOLDER"))
        self.btn_open.clicked.connect(self._open_folder)
        self.btn_toggle = QPushButton(
            load_icon("refresh"), self.loc.t("disable_mod", "DISABLE")
        )
        self.btn_toggle.clicked.connect(self._toggle_mod)
        self.btn_delete = QPushButton(
            load_icon("trash"), self.loc.t("delete", "DELETE").upper()
        )
        self.btn_delete.setObjectName("danger")
        self.btn_delete.clicked.connect(self._delete)
        actions.addWidget(self.btn_open)
        actions.addWidget(self.btn_toggle)
        actions.addWidget(self.btn_delete)
        btn_rollback = QPushButton(self.loc.t("mod_rollback", "ROLLBACK"))
        btn_rollback.clicked.connect(self._rollback_selected)
        actions.addWidget(btn_rollback)
        actions.addStretch()
        detail_layout.addLayout(actions)

        splitter.addWidget(self.detail)
        splitter.setSizes([380, 620])
        layout.addWidget(splitter, 1)

        populate_game_filter(
            self.game_filter, self.config, None, self.loc.t("all_games", "ALL GAMES")
        )
        self.scan()

    def refresh_games(self) -> None:
        populate_game_filter(
            self.game_filter,
            self.config,
            self.store.registry,
            self.loc.t("all_games", "ALL GAMES"),
        )
        self.scan()

    def scan(self) -> None:
        game_id = selected_game_id(self.game_filter)
        previous = self._selected_key()
        self._rows.clear()
        self.list.blockSignals(True)
        self.list.clear()

        rows: list[tuple[InstalledMod, Path]] = []
        for game, install_root in self.config.iter_game_dirs():
            if game_id not in (ALL_GAMES, game.id):
                continue
            if valid_id(game.id):
                try:
                    publish(self.config, game.id, self._profile_store)
                except OSError:
                    pass  # A read-only profile must still be browsable.
            for mod in scan_installed_mods(install_root, game.id):
                rows.append((mod, install_root))
            for mod in scan_disabled_mods(install_root, game.id):
                rows.append((mod, disabled_root(install_root)))

        rows.sort(
            key=lambda row: (
                self.config.game_name(row[0].game_id),
                not row[0].enabled,
                row[0].name.lower(),
            )
        )
        self._refresh_profiles(game_id)

        for mod, install_root in rows:
            game = self.config.game(mod.game_id)
            game_name = game.name if game else mod.game_id
            key = f"{mod.game_id}:{mod.mod_id}"
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QSize(0, 62))
            self.list.addItem(item)
            self.list.setItemWidget(
                item, ModRow(mod.display_name, f"{mod.version_label}  ·  {game_name}")
            )
            self._rows[key] = (mod, install_root)
            if key == previous:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)

        self.section.setText(
            f"{self.loc.t('installed_mods', 'INSTALLED MODS')} ({len(rows)})"
        )
        self.list.setVisible(bool(rows))
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._update_detail()

    def _selected_key(self) -> str:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else ""

    def _selected(self) -> tuple[InstalledMod, Path] | None:
        key = self._selected_key()
        return self._rows.get(key) if key else None

    def _on_select(self, current: QListWidgetItem | None, previous=None) -> None:
        self._update_detail()

    def _update_detail(self) -> None:
        selected = self._selected()
        if selected is None:
            self.detail_icon.clear_cover("")
            self.detail_game.setText("")
            self.detail_title.setText(self.loc.t("select_mod", "SELECT A MOD"))
            self.detail_meta.setText("")
            self.detail_badge.hide()
            self.package_label.hide()
            self.detail_path.setText("")
            self.detail_path.hide()
            self.description_label.hide()
            self.detail_description.setText("")
            self.detail_description.hide()
            self.detail_entry.setText("")
            self.detail_entry.hide()
            self.detail_hint.setText(
                self.loc.t(
                    "empty_installed",
                    "No mods installed for this profile.\n"
                    "Browse the catalog and hit Install to get started.",
                )
            )
            self.detail_hint.show()
            self.btn_open.setEnabled(False)
            self.btn_toggle.setEnabled(False)
            self.btn_delete.setEnabled(False)
            return

        mod, _install_root = selected
        game = self.config.game(mod.game_id)
        game_name = game.name if game else mod.game_id
        self.detail_icon.set_cover(initial_pixmap(mod.display_name, 84))
        self.detail_game.setText(game_name.upper())
        self.detail_title.setText(mod.display_name)
        self.detail_meta.setText(f"{mod.version_label}  ·  {mod.author or mod.mod_id}")
        self.detail_badge.setText(
            self.loc.t("enabled", "ENABLED") if mod.enabled
            else self.loc.t("disabled", "DISABLED")
        )
        self.detail_badge.show()
        self.detail_hint.hide()
        self.package_label.show()
        self.detail_path.setText(str(mod.path))
        self.detail_path.show()
        self.description_label.setVisible(bool(mod.description))
        self.detail_description.setText(mod.description)
        self.detail_description.setVisible(bool(mod.description))
        if mod.entry_asset:
            self.detail_entry.setText(
                f"{self.loc.t('entry_asset', 'Entry Asset:').rstrip(':')}: {mod.entry_asset}"
            )
            self.detail_entry.show()
        else:
            self.detail_entry.hide()
        self.btn_open.setEnabled(True)
        self.btn_toggle.setEnabled(True)
        self.btn_toggle.setText(
            self.loc.t("disable_mod", "DISABLE") if mod.enabled
            else self.loc.t("enable_mod", "ENABLE")
        )
        self.btn_delete.setEnabled(True)

    def _import_zip(self):
        game_id = self._profile_game_id()
        path, _ = QFileDialog.getOpenFileName(
            self, self.loc.t("import_zip", "IMPORT ZIP"), "", "ZIP (*.zip)"
        )
        if not path:
            return
        if QMessageBox.question(
            self, self.loc.t("import_zip", "IMPORT ZIP"),
            self.loc.t("import_zip_confirm", "Install this local package? Only import mods you trust.")
            + "\n" + game_id
        ) != QMessageBox.StandardButton.Yes:
            return
        self._run_mod_jobs([(Path(path).name, import_zip,
                             (path, self.config.install_dir_for(game_id), game_id))])

    def _recover_backup(self):
        game_id = self._profile_game_id()
        root = Path(self.config.install_dir_for(game_id))
        candidates = []
        for parent in (root, disabled_root(root)):
            if not parent.is_dir():
                continue
            for backup in parent.glob(".*.previous"):
                mod_id = backup.name[1:-len(".previous")]
                if (backup.is_dir() and not backup.is_symlink()
                        and not (root / mod_id).exists()
                        and not (disabled_root(root) / mod_id).exists()):
                    candidates.append((parent, mod_id))
        if not candidates:
            QMessageBox.information(self, self.loc.t("mod_recover", "RECOVER"),
                                    self.loc.t("mod_recover_none", "No missing mods with backups."))
            return
        labels = [f"{mod_id} — {parent}" for parent, mod_id in candidates]
        choice, ok = QInputDialog.getItem(self, self.loc.t("mod_recover", "RECOVER"),
                                         self.loc.t("mod_recover_pick", "Select backup to restore"),
                                         labels, 0, False)
        if ok:
            parent, mod_id = candidates[labels.index(choice)]
            self._run_mod_jobs([(mod_id, recover_missing_mod, (parent, mod_id))])

    def _show_job_history(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.loc.t("job_history", "HISTORY"))
        layout = QVBoxLayout(dialog)
        entries = QListWidget()
        for row in reversed(JobHistory(CONFIG_DIR / "job-history.json").load()):
            status = self.loc.t("job_" + row["status"], row["status"].capitalize())
            entries.addItem(f'{row["time"]} — {row["name"]} — {status}')
        layout.addWidget(entries)
        close = QPushButton(self.loc.t("job_close", "Close"))
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.resize(640, 420)
        dialog.exec()

    def _run_mod_jobs(self, jobs):
        while jobs:
            jobs = self._run_job_batch(jobs)

    def _run_job_batch(self, jobs):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.loc.t("mod_updates", "UPDATES"))
        dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        layout = QVBoxLayout(dialog)
        label = QLabel(self.loc.t("mod_working", "Working…"))
        layout.addWidget(label)
        worker = ModJobs(jobs)
        entries = QListWidget()
        for name, _, _ in jobs:
            entries.addItem(f"{name} — " + self.loc.t("job_pending", "Pending"))
        layout.addWidget(entries)
        cancel = QPushButton(self.loc.t("job_cancel_remaining", "Cancel remaining"))
        layout.addWidget(cancel)
        def request_cancel():
            worker.queue.cancel()
            cancel.setEnabled(False)
        cancel.clicked.connect(request_cancel)
        def show_progress(index, result):
            status = self.loc.t("job_" + result.status, result.status.capitalize())
            entries.item(index).setText(f"{result.name} — {status}")
            label.setText(f"{index + 1}/{len(jobs)}")
        worker.progress.connect(show_progress)
        def finish():
            cancel.setEnabled(False)
            done = QPushButton(self.loc.t("job_close", "Close"))
            done.clicked.connect(dialog.accept)
            layout.addWidget(done)
        worker.finished.connect(finish)
        # Escape must not close the modal while disk operations are running.
        dialog.reject = lambda: None
        worker.start()
        dialog.exec()
        worker.wait()
        self.scan()
        self.mods_changed.emit("")
        try:
            JobHistory(CONFIG_DIR / "job-history.json").append(worker.queue.results)
        except OSError as exc:
            QMessageBox.warning(self, self.loc.t("error", "Error"), str(exc))
        if worker.errors:
            QMessageBox.warning(self, self.loc.t("error", "Error"), "\n".join(worker.errors))
        retry = [job for job, result in zip(jobs, worker.queue.results)
                 if result.status == "failed" and job[1] is update_mod]
        if retry and QMessageBox.question(
            self, self.loc.t("job_retry", "Retry failed updates"),
            self.loc.t("job_retry_confirm", "Retry failed updates?")
        ) == QMessageBox.StandardButton.Yes:
            return retry
        return []

    def _update_all(self):
        registry = self.store.registry
        if registry is None:
            QMessageBox.information(self, self.loc.t("mod_updates", "UPDATES"),
                                    self.loc.t("mod_registry_missing", "Load the catalog first."))
            return
        rows = list(self._rows.values())
        updates = find_updates((mod for mod, _ in rows), registry)
        jobs = []
        labels = []
        for update in updates:
            local, remote = update.installed, update.available
            root = next(root for mod, root in rows if mod is local)
            if Path(local.path) != root / local.mod_id or not remote.sha256:
                continue
            jobs.append((local.display_name, update_mod, (root, remote, local.version)))
            labels.append(f"{local.display_name}: {local.version} → {remote.version}")
        if not jobs:
            QMessageBox.information(self, self.loc.t("mod_updates", "UPDATES"),
                                    self.loc.t("mod_no_updates", "No verified updates available."))
            return
        if QMessageBox.question(self, self.loc.t("mod_update_all", "Update all"),
                                "\n".join(labels)) == QMessageBox.StandardButton.Yes:
            self._run_mod_jobs(jobs)

    def _rollback_selected(self):
        selected = self._selected()
        if selected is None:
            return
        mod, root = selected
        if Path(mod.path) != root / mod.mod_id:
            return
        if QMessageBox.question(self, self.loc.t("mod_rollback", "ROLLBACK"),
                                mod.display_name) == QMessageBox.StandardButton.Yes:
            self._run_mod_jobs([(mod.display_name, rollback_mod, (root, mod.mod_id))])

    def _profile_game_id(self) -> str:
        game_id = selected_game_id(self.game_filter)
        return self.config.active_game_id if game_id == ALL_GAMES else game_id

    def _refresh_profiles(self, game_id: str | None = None) -> None:
        if not hasattr(self, "profile_combo"):
            return
        game_id = game_id or selected_game_id(self.game_filter)
        current = self.profile_combo.currentData()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for profile in sorted(
            self._profile_store.collection.profiles.values(), key=lambda item: item.name.lower()
        ):
            if game_id not in (ALL_GAMES, profile.game_id):
                continue
            label = profile.name if game_id != ALL_GAMES else f"{profile.name} ({profile.game_id})"
            self.profile_combo.addItem(label, profile.name)
        if current:
            index = self.profile_combo.findData(current)
            if index >= 0:
                self.profile_combo.setCurrentIndex(index)
        self.profile_combo.blockSignals(False)

    def _selected_profile_name(self) -> str:
        data = self.profile_combo.currentData()
        return str(data or "")

    def _save_profile(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            self.loc.t("save_profile", "Save Profile"),
            self.loc.t("profile_name", "Profile name:"),
            text=self._selected_profile_name(),
        )
        if not accepted or not name.strip():
            return
        name = name.strip()
        game_id = self._profile_game_id()
        enabled = [
            mod.mod_id for mod, _root in self._rows.values()
            if mod.game_id == game_id and mod.enabled
        ]
        disabled = [
            mod.mod_id for mod, _root in self._rows.values()
            if mod.game_id == game_id and not mod.enabled
        ]
        profile = self._profile_store.get(name)
        if profile is None:
            self._profile_store.create(name, game_id=game_id, enabled=enabled, disabled=disabled)
        else:
            profile.game_id = game_id
            profile.enabled = enabled
            profile.disabled = disabled
        try:
            self._profile_store.save()
        except (OSError, ProfileError) as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))
            return
        self._refresh_profiles(game_id)

    def _apply_profile(self) -> None:
        name = self._selected_profile_name()
        profile = self._profile_store.get(name)
        if profile is None:
            return
        answer = QMessageBox.question(
            self,
            self.loc.t("apply_profile", "Apply Profile"),
            self.loc.t(
                "apply_profile_confirm",
                "Apply this profile? Enabled and disabled mods will be moved on disk.",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            apply_profile(self.config, profile.game_id, self._profile_store, name)
        except (OSError, ValueError, StorageError) as exc:
            QMessageBox.warning(self, "Workmods", str(exc))
            return
        self.scan()
        self.mods_changed.emit("")

    def _export_profile(self) -> None:
        name = self._selected_profile_name()
        if not name:
            return
        path, _selected = QFileDialog.getSaveFileName(
            self,
            self.loc.t("export_profile", "Export Profile"),
            f"{name}.json",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            self._profile_store.export_profile(name, path)
        except ProfileError as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))

    def _import_profile(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            self.loc.t("import_profile", "Import Profile"),
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            profile = self._profile_store.import_profile(path, overwrite=True)
            self._profile_store.save()
        except (OSError, ProfileError) as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))
            return
        self._refresh_profiles(profile.game_id)

    def _edit_preset(self) -> None:
        name = self._selected_profile_name()
        profile = self._profile_store.get(name)
        if profile is None:
            return
        preset_name, accepted = QInputDialog.getText(
            self,
            self.loc.t("settings_preset", "Settings Preset"),
            self.loc.t("preset_name", "Preset name:"),
            text=profile.active_preset,
        )
        if not accepted or not preset_name.strip():
            return
        text, accepted = QInputDialog.getMultiLineText(
            self,
            self.loc.t("settings_preset", "Settings Preset"),
            self.loc.t("preset_json", "Settings JSON:"),
            json.dumps(profile.settings, indent=2, ensure_ascii=False),
        )
        if not accepted:
            return
        try:
            settings = json.loads(text or "{}")
        except ValueError as exc:
            QMessageBox.warning(self, self.loc.t("error", "Error"), str(exc))
            return
        if not isinstance(settings, dict):
            QMessageBox.warning(
                self, self.loc.t("error", "Error"),
                self.loc.t("preset_object", "Settings must be a JSON object."),
            )
            return
        try:
            profile.save_preset(preset_name.strip(), settings)
            self._profile_store.save()
        except (OSError, ProfileError) as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))

    def _toggle_mod(self) -> None:
        selected = self._selected()
        if selected is None:
            return
        mod, install_root = selected
        try:
            if mod.enabled:
                disable_mod(install_root, mod.mod_id)
            else:
                enable_mod(install_root.parent if install_root.name == ".workmods-disabled" else install_root, mod.mod_id)
        except Exception as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))
            return
        self.scan()
        self.mods_changed.emit(mod.mod_id)

    def _delete(self) -> None:
        selected = self._selected()
        if selected is None:
            return
        mod, install_root = selected
        answer = QMessageBox.question(
            self,
            self.loc.t("delete", "Delete"),
            f"{self.loc.t('delete_confirm', 'Delete this mod folder?')}\n\n{mod.path}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            uninstall_mod(install_root, mod.mod_id)
        except Exception as exc:
            QMessageBox.critical(self, self.loc.t("error", "Error"), str(exc))
            return
        self.scan()
        self.mods_changed.emit(mod.mod_id)

    def _open_folder(self) -> None:
        selected = self._selected()
        if selected is not None:
            open_folder(selected[0].path)


__all__ = ["InstalledTab"]
