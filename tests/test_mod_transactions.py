import zipfile

import pytest

from workmods import mod_transactions as tx
from workmods.models import Mod
from workmods.storage import StorageError, sha256_file, write_mod_meta


@pytest.fixture
def package(tmp_path, monkeypatch):
    root = tmp_path / "mods"
    target = root / "example"
    target.mkdir(parents=True)
    (target / "asset.txt").write_text("old")
    write_mod_meta(target, {"id": "example", "game_id": "game", "version": "1.0"})
    archive = tmp_path / "new.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("asset.txt", "new")
    mod = Mod("example", game_id="game", version="1.1",
              download_url="https://example.com/mod.zip", sha256=sha256_file(archive))
    monkeypatch.setattr(tx, "download_file", lambda url, dest: dest.write_bytes(archive.read_bytes()))
    return root, target, mod


def test_update_and_rollback(package):
    root, target, mod = package
    tx.update_mod(root, mod, "1.0")
    assert (target / "asset.txt").read_text() == "new"
    tx.rollback_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "old"
    tx.rollback_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "new"


def test_bad_checksum_preserves_files(package):
    root, target, mod = package
    mod.sha256 = "0" * 64
    with pytest.raises(StorageError, match="Checksum"):
        tx.update_mod(root, mod, "1.0")
    assert (target / "asset.txt").read_text() == "old"


def test_stale_version_preserves_files(package):
    root, target, mod = package
    with pytest.raises(StorageError, match="changed"):
        tx.update_mod(root, mod, "0.9")
    assert (target / "asset.txt").read_text() == "old"


def test_missing_backup(package):
    root, target, mod = package
    with pytest.raises(StorageError, match="No previous"):
        tx.rollback_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "old"


def test_failed_replacement_restores_original(package, monkeypatch):
    root, target, mod = package
    from pathlib import Path
    rename = Path.rename

    def fail_staged(self, destination):
        if self.name == mod.id and self.parent.name == "staging":
            raise OSError("simulated rename failure")
        return rename(self, destination)

    monkeypatch.setattr(Path, "rename", fail_staged)
    with pytest.raises(OSError, match="simulated"):
        tx.update_mod(root, mod, "1.0")
    assert (target / "asset.txt").read_text() == "old"


def test_failed_rollback_restoration_keeps_recovery_copy(package, monkeypatch):
    root, target, mod = package
    tx.update_mod(root, mod, "1.0")
    from pathlib import Path
    rename = Path.rename

    def fail_restore(self, destination):
        if self.name == "current" or self.name.endswith(".previous"):
            raise OSError("simulated disk failure")
        return rename(self, destination)

    monkeypatch.setattr(Path, "rename", fail_restore)
    with pytest.raises(OSError):
        tx.rollback_mod(root, mod.id)
    copies = list(root.glob(".workmods-rollback-*/current/asset.txt"))
    assert len(copies) == 1
    assert copies[0].read_text() == "new"


def test_wrong_backup_identity(package):
    root, target, mod = package
    tx.update_mod(root, mod, "1.0")
    write_mod_meta(root / ".example.previous", {"id": "other", "game_id": "game"})
    with pytest.raises(StorageError, match="identity"):
        tx.rollback_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "new"


def test_wrong_installed_identity(package):
    root, target, mod = package
    write_mod_meta(target, {"id": "other", "game_id": "game", "version": "1.0"})
    with pytest.raises(StorageError, match="changed"):
        tx.update_mod(root, mod, "1.0")
    assert (target / "asset.txt").read_text() == "old"


def test_recover_missing_mod(package):
    root, target, mod = package
    target.rename(root / ".example.previous")
    assert tx.recover_missing_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "old"
    assert not tx.recover_missing_mod(root, mod.id)


def test_recovery_never_replaces_active_mod(package):
    root, target, mod = package
    tx.update_mod(root, mod, "1.0")
    assert not tx.recover_missing_mod(root, mod.id)
    assert (target / "asset.txt").read_text() == "new"
