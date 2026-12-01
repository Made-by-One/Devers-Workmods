"""Transactional mod replacement with one retained previous version."""
from pathlib import Path
import tempfile
import shutil
from contextlib import contextmanager

from workmods.storage import (
    StorageError, download_file, install_package, read_mod_meta, sha256_file,
)
from workmods.updater import is_newer


@contextmanager
def _workspace(root, prefix):
    """Retain recovery files if any operation or restoration fails."""
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=root))
    try:
        yield path
    except BaseException:
        # Never delete a workspace that may hold the only surviving version.
        raise
    else:
        shutil.rmtree(path, ignore_errors=True)


def _paths(root, mod_id):
    root = Path(root)
    if not mod_id or mod_id.startswith(".") or any(c in mod_id for c in "/\\:"):
        raise StorageError("Invalid mod id")
    target = root / mod_id
    backup = root / ("." + mod_id + ".previous")
    if target.is_symlink() or backup.is_symlink():
        raise StorageError("Symlink mod paths are not supported")
    return target, backup


def update_mod(root, mod, expected_version):
    target, backup = _paths(root, mod.id)
    if not target.is_dir():
        raise StorageError("Installed mod is missing")
    meta = read_mod_meta(target)
    if (meta.get("id") != mod.id
            or meta.get("version") != expected_version
            or meta.get("game_id", "default") != mod.game_id
            or not is_newer(mod.version, expected_version)):
        raise StorageError("Installed mod changed; refresh the list")
    if not mod.sha256:
        raise StorageError("Updates require a registry SHA-256 checksum")
    with _workspace(target.parent, ".workmods-update-") as tmp:
        tmp = Path(tmp)
        archive = tmp / "package.zip"
        staging_root = tmp / "staging"
        staging_root.mkdir()
        download_file(mod.download_url, archive)
        if sha256_file(archive).lower() != mod.sha256.lower():
            raise StorageError("Checksum mismatch")
        staged = install_package(archive, staging_root, mod.id, mod.to_dict())
        # Keep the older backup until replacement succeeds.
        older = tmp / "older"
        if backup.exists():
            backup.rename(older)
        try:
            target.rename(backup)
            try:
                staged.rename(target)
            except Exception:
                backup.rename(target)
                raise
        except Exception:
            if older.exists() and not backup.exists():
                older.rename(backup)
            raise
    return target


def rollback_mod(root, mod_id):
    target, backup = _paths(root, mod_id)
    if not target.is_dir() or not backup.is_dir():
        raise StorageError("No previous version available")
    current_meta = read_mod_meta(target)
    previous_meta = read_mod_meta(backup)
    if (current_meta.get("id") != mod_id or previous_meta.get("id") != mod_id
            or current_meta.get("game_id") != previous_meta.get("game_id")):
        raise StorageError("Backup identity does not match installed mod")
    # Keep both versions, allowing the rollback to be reversed.
    with _workspace(target.parent, ".workmods-rollback-") as tmp:
        current = Path(tmp) / "current"
        target.rename(current)
        try:
            backup.rename(target)
            try:
                current.rename(backup)
            except Exception:
                target.rename(backup)
                raise
        except Exception:
            current.rename(target)
            raise
    return target


def recover_missing_mod(root, mod_id):
    """Restore a missing active directory only from an unambiguous backup.

    Call only when no other process is modifying this installation root.
    Existing active directories and recovery workspaces are never deleted.
    """
    target, backup = _paths(root, mod_id)
    if target.exists():
        return False
    if not backup.is_dir():
        return False
    meta = read_mod_meta(backup)
    if meta.get("id") != mod_id:
        raise StorageError("Backup identity does not match missing mod")
    backup.rename(target)
    return True
